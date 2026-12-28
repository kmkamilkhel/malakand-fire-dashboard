"""Burn severity of one fire from open Sentinel-2 or Landsat images, with a short PDF report.

Input:  a fire boundary (Shapefile, GeoPackage, GeoJSON or KML) and the fire date.
Output: a folder with report.pdf, severity rasters (GeoTIFF) and severity_table.csv.

    python scripts/burn_severity.py --boundary fire.shp --start 2025-06-08 --end 2025-06-13 --name "Batkhela fire"

Images come from open STAC catalogues (no account): Sentinel-2 Collection 1 L2A from Earth Search, Landsat Collection 2
Level 2 from the Planetary Computer. Fires before 2017 use Landsat. Prepared image stacks are kept in the output
folder, so a repeated run does not read them again.
"""
import argparse
import datetime as dt
import os
import re
import sys
import time
import traceback
import warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import common as c

c.setup_gdal()
import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import cartopy.crs as ccrs
import cmcrameri.cm as cmc
import eofigs
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pystac_client
import rasterio
import shapely
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import BoundaryNorm, ListedColormap
from odc.geo.geobox import GeoBox
from rasterio.enums import Resampling
from rasterio.errors import RasterioError, RasterioIOError
from rasterio.features import geometry_mask
from rasterio.vrt import WarpedVRT
from tqdm import tqdm

POOL = ThreadPoolExecutor(4)      # one pool for the whole run: on Windows, GDAL can lock up when reader threads end while others start
HTTP = dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT="30", GDAL_HTTP_CONNECTTIMEOUT="15", GDAL_HTTP_MAX_RETRY="3",
            GDAL_HTTP_RETRY_DELAY="1")

# dNBR limits (x1000) of Key and Benson (2006); not calibrated for Pakistan
CLASSES = [("Enhanced regrowth", -10000, -100, "#7a9f4b"), ("Unburned", -100, 100, "#e4e4dc"), ("Low", 100, 270, "#f7dc8c"),
           ("Moderate-low", 270, 440, "#f0a552"), ("Moderate-high", 440, 660, "#d9604e"), ("High", 660, 10000, "#5c1f1a")]
S2 = dict(name="Sentinel-2 L2A", url="https://earth-search.aws.element84.com/v1", collection="sentinel-2-c1-l2a", res=20,
          bands=dict(red="red", nir="nir08", swir="swir22", qa="scl"))
LS = dict(name="Landsat C2 L2", url="https://planetarycomputer.microsoft.com/api/stac/v1", collection="landsat-c2-l2", res=30,
          bands=dict(red="red", nir="nir08", swir="swir22", qa="qa_pixel"))


def arguments():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--boundary", required=True, help="fire boundary file")
    p.add_argument("--start", "--date", dest="start", required=True, help="fire start date, YYYY-MM-DD")
    p.add_argument("--end", help="last day of the fire (default: start date)")
    p.add_argument("--name", help="fire name for the report (default: file name)")
    p.add_argument("--author", default="", help="author written into the PDF properties (default: empty)")
    p.add_argument("--sensor", choices=["auto", "sentinel2", "landsat"], default="auto")
    p.add_argument("--window", type=int, default=45, help="days searched before and after the fire (default 45)")
    p.add_argument("--out", help="output folder (default: outputs/burn_severity/<name>_<date>)")
    return p.parse_args()


def read_boundary(path):
    g = gpd.read_file(path)
    if g.crs is None:
        raise SystemExit("The boundary file has no coordinate system.")
    shape = shapely.make_valid(shapely.union_all(g.to_crs(4326).geometry.values))
    if shape.is_empty or shape.area == 0:
        raise SystemExit("The boundary file holds no polygon.")
    g = gpd.GeoSeries([shape], crs=4326)
    return g.to_crs(g.estimate_utm_crs())


def search(src, bounds, first, last):
    modifier = None
    if src is LS:
        import planetary_computer
        modifier = planetary_computer.sign_inplace
    cat = pystac_client.Client.open(src["url"], modifier=modifier)
    q = {"eo:cloud_cover": {"lt": 80}}
    if src is LS:
        q["landsat:collection_category"] = {"in": ["T1"]}
    items = list(cat.search(collections=[src["collection"]], bbox=bounds, datetime=f"{first}/{last}", query=q).items())
    if src is LS:      # Landsat 7 images after May 2003 have gaps
        items = [i for i in items if not (i.properties["platform"] == "landsat-7" and i.datetime.year >= 2003)]
    return items


def reflectance(ds, src, items):
    """Scaled reflectance and a clear-sky mask. Scale and offset are read from the catalogue for Sentinel-2."""
    b = src["bands"]
    qa = ds["qa"]
    if src is S2:
        info = {(i.assets[b[k]].extra_fields["raster:bands"][0]["scale"], i.assets[b[k]].extra_fields["raster:bands"][0]["offset"])
                for i in items for k in ("red", "nir", "swir")}
        if len(info) != 1:
            raise SystemExit(f"Images with different scaling: {info}")
        scale, offset = info.pop()
        clear = np.isin(qa, [2, 4, 5, 7])              # dark, vegetation, bare, unclassified (fresh burns are often called dark)
    else:
        scale, offset = 0.0000275, -0.2
        clear = (qa != 1) & ((qa & 0b10111111) == 0)   # fill, dilated cloud, cirrus, cloud, shadow, snow, water
    out = {}
    for k in ("red", "nir", "swir"):
        v = ds[k]
        clear = clear & (v > 0)
        out[k] = (v * scale + offset).astype("float32")
        clear = clear & (out[k] > 0)                   # deep shadow can give zero or negative reflectance
    for k in out:
        out[k][~clear] = np.nan
    return out, clear


def read(href, box, nearest, tries=5):
    """One band on the output grid; 0 = no data. A failed read is repeated and never stored as a gap."""
    for t in range(tries):
        try:
            with rasterio.Env(**HTTP), rasterio.open(href) as d:
                if d.crs is None or d.transform.is_identity:
                    raise RasterioIOError("file without georeference")
                with WarpedVRT(d, crs=str(box.crs), transform=box.affine, width=box.shape.x, height=box.shape.y, src_nodata=0, nodata=0,
                               resampling=Resampling.nearest if nearest else Resampling.bilinear) as v:
                    return v.read(1)
        except RasterioError as e:
            if t == tries - 1:
                raise SystemExit(f"{href.split('?')[0].split('/')[-1]} could not be read ({type(e).__name__}). Run the same command again.")
            time.sleep(3 * (t + 1))


def load(items, src, box):
    """All bands of one date. Neighbouring scenes are joined; scenes in the output projection come first, as they need no resampling."""
    zone = str(box.crs).split(":")[-1]
    items = sorted(items, key=lambda i: (str(i.properties.get("proj:code", i.properties.get("proj:epsg"))).split(":")[-1] != zone, i.id))
    jobs = [(k, i) for k in src["bands"] for i in items]
    got = list(POOL.map(lambda j: read(j[1].assets[src["bands"][j[0]]].href, box, j[0] == "qa"), jobs))
    n, out = len(items), {}
    use = np.zeros((box.shape.y, box.shape.x), "int8")        # one scene per pixel, the same for every band
    has = [np.all([got[jobs.index((k, i))] > 0 for k in src["bands"]], 0) for i in items]
    for m in range(n - 1, -1, -1):
        use[has[m]] = m
    for k in src["bands"]:
        out[k] = np.take_along_axis(np.stack([got[jobs.index((k, i))] for i in items]), use[None].astype("int64"), 0)[0]
    return out


def composite(label, src, items, box, inside, folder, target=0.98):
    """Mean of the two clear looks nearest to the fire, for each pixel. Later looks are left out, because regrowth hides the burn."""
    f = folder / f"{label}_{src['collection']}.npz"
    if f.exists():
        z = np.load(f, allow_pickle=False)
        return {k: z[k] for k in ("red", "nir", "swir")}, z["count"], [str(d) for d in z["dates"]]
    days = {}
    for i in items:
        days.setdefault(i.datetime.date().isoformat(), []).append(i)
    order = sorted(days, reverse=label == "before")    # nearest to the fire first
    kept, used = {"red": [], "nir": [], "swir": []}, []
    count = np.zeros(box.shape, "int16")
    for d in tqdm(order, desc=f"Images {label} the fire"):
        r, clear = reflectance(load(days[d], src, box), src, days[d])
        if clear[inside].mean() < 0.4:
            continue
        more = clear & (count < 2)
        for k in kept:
            kept[k].append(np.where(more, r[k], np.nan))
        count += clear
        used.append(d)
        if (count[inside] >= 2).mean() >= target or len(used) == 6:
            break
    if not used:
        raise SystemExit(f"No clear image {label} the fire. Try a larger --window.")
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        r = {k: np.nanmean(np.stack(v), 0) for k, v in kept.items()}
    tmp = f.with_suffix(".tmp.npz")
    np.savez_compressed(tmp, count=count, dates=np.array(sorted(used)), **r)
    tmp.replace(f)
    return r, count, sorted(used)


def nbr(r):
    with np.errstate(all="ignore"):
        return (r["nir"] - r["swir"]) / (r["nir"] + r["swir"])


def write_tif(path, a, box, dtype, nodata, **tags):
    with rasterio.open(path, "w", driver="GTiff", height=a.shape[0], width=a.shape[1], count=1, dtype=dtype, nodata=nodata,
                       crs=str(box.crs), transform=box.affine, compress="deflate") as d:
        d.write(np.where(np.isfinite(a), a, nodata).astype(dtype), 1)
        d.update_tags(**tags)


def picture(r):
    """Shortwave infrared, near infrared, red: healthy vegetation green, burned ground dark red."""
    lim = {"swir": .40, "nir": .45, "red": .25}
    p = np.stack([np.clip(r[k] / lim[k], 0, 1) for k in ("swir", "nir", "red")], -1) ** .8
    return np.where(np.isfinite(p), p, .75)


def report(path, author, name, src, fire, box, before, after, sev, dnbr, table, facts):
    eofigs.set_style(journal="custom", font="Arial", bold=True, labels="A")
    x0, y0, x1, y1 = box.extent.boundingbox
    ext = [x0, x1, y0, y1]
    utm = fire.crs.to_epsg()
    proj = ccrs.UTM(utm % 100, southern_hemisphere=utm // 100 == 327)
    with PdfPages(path, metadata={"Title": f"Burn severity report: {name}", "Author": author or None, "Creator": None, "Producer": None}) as pdf:
        fig = plt.figure(figsize=(8.27, 11.69), layout="none")
        fig.text(.07, .955, "Burn severity report", fontsize=18, fontweight="bold")
        fig.text(.07, .932, f"{name}, {facts['when']}", fontsize=12)
        fig.text(.07, .905, facts["summary"], fontsize=9.5, fontweight="normal", va="top", linespacing=1.45, wrap=True)
        cmap = ListedColormap([k[3] for k in CLASSES])
        panels = [("Before the fire: " + facts["d0"], picture(before), {}), ("After the fire: " + facts["d1"], picture(after), {}),
                  ("Change in burn ratio, dNBR", dnbr, dict(cmap=cmc.lajolla_r, vmin=-.1, vmax=.8)),
                  ("Burn severity class", sev, dict(cmap=cmap, norm=BoundaryNorm(np.arange(-.5, 6), 6)))]
        # panel size follows the shape of the area, so there are no gaps between maps
        w = min(.41, .325 * 11.69 / 8.27 * (x1 - x0) / (y1 - y0))
        h = w * 8.27 / 11.69 * (y1 - y0) / (x1 - x0)
        top = .80
        low = top - 2 * h - .045
        for i, (title, a, kw) in enumerate(panels):
            ax = fig.add_axes([.07 + .455 * (i % 2), top - h if i < 2 else low, w, h], projection=proj)
            im = ax.imshow(np.ma.masked_invalid(a) if a.ndim == 2 else a, extent=ext, origin="upper", transform=proj, **{"interpolation": "nearest", **kw})
            ax.set_facecolor("#bdbdbd")
            ax.add_geometries(fire.geometry, crs=proj, facecolor="none", edgecolor="#000000" if i > 1 else "#ffffff", linewidth=1.1)
            ax.set_title(f"{'ABCD'[i]}  {title}", loc="left", fontsize=9)
            ax.set_extent(ext, crs=proj)
            if i == 0:
                eofigs.add_scale_bar(ax)
                eofigs.add_north_arrow(ax)
            if i == 2:
                cb = fig.colorbar(im, cax=fig.add_axes([.10, low - .03, .33, .012]), orientation="horizontal", extend="both")
                cb.ax.tick_params(labelsize=8)
        ax = fig.add_axes([.525, low - .08, .41, .065])
        ax.axis("off")
        ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, fc=k[3], ec="#555555", lw=.4, label=k[0]) for k in CLASSES],
                  ncol=3, loc="upper center", frameon=False, fontsize=8, handlelength=1.2, columnspacing=1)
        fig.text(.07, low - .095, "White or black line: fire boundary supplied. Grey: no clear observation. A and B: shortwave infrared, near infrared, red.",
                 fontsize=7.5, fontweight="normal")
        pdf.savefig(fig)
        fig.savefig(path.with_name("page_1.png"), dpi=200, metadata={"Software": None})
        plt.close(fig)

        fig = plt.figure(figsize=(8.27, 11.69), layout="none")
        fig.text(.07, .95, "Area by severity class", fontsize=13, fontweight="bold")
        ax = fig.add_axes([.07, .765, .86, .17])
        ax.axis("off")
        rows = [[r["class"], r["dNBR range"], f"{r['area_ha']:,.0f}", f"{r['share_percent']:.1f}"] for _, r in table.iterrows()]
        t = ax.table(cellText=rows, colLabels=["Class", "dNBR", "Area (ha)", "Share of boundary (%)"], loc="upper center", cellLoc="right",
                     colLoc="right", edges="open", colWidths=[.34, .24, .2, .22])
        t.auto_set_font_size(False), t.set_fontsize(9.5), t.scale(1, 1.35)
        for (i, j), cell in t.get_celld().items():
            cell.set_text_props(ha="left" if j == 0 else "right", fontweight="bold" if i == 0 else "normal")
        fig.canvas.draw()
        inv = ax.transAxes.inverted()
        bb = [t[i, 0].get_window_extent().transformed(inv) for i in range(len(rows) + 1)]
        for y, lw in ((bb[0].y1, 1.3), (bb[0].y0, .7), (bb[-1].y0, 1.3)):
            ax.plot([0, 1], [y, y], color="k", lw=lw, transform=ax.transAxes, clip_on=False)
        ax.set_xlim(0, 1), ax.set_ylim(0, 1)
        y = .725
        for head, lines in facts["text"]:
            fig.text(.07, y, head, fontsize=13, fontweight="bold")
            y -= .022
            for line in lines:
                s = fig.text(.07, y, line, fontsize=9.5, fontweight="normal", va="top", linespacing=1.4)
                fig.canvas.draw()
                y = fig.transFigure.inverted().transform(s.get_window_extent())[0][1] - .008
            y -= .022
        pdf.savefig(fig)
        fig.savefig(path.with_name("page_2.png"), dpi=200, metadata={"Software": None})
        plt.close(fig)


def fold(s, n=112):
    import textwrap
    return "\n".join(textwrap.wrap(s, n))


def main():
    a = arguments()
    start = dt.date.fromisoformat(a.start)
    end = dt.date.fromisoformat(a.end) if a.end else start
    if end < start:
        raise SystemExit("The end date is before the start date.")
    name = a.name or Path(a.boundary).stem.replace("_", " ")
    src = {"sentinel2": S2, "landsat": LS}.get(a.sensor) or (S2 if start.year >= 2017 else LS)
    out = Path(a.out) if a.out else c.ROOT / "outputs" / "burn_severity" / f"{re.sub('[^A-Za-z0-9]+', '_', name).strip('_')}_{start}"
    out.mkdir(parents=True, exist_ok=True)

    fire = read_boundary(a.boundary)
    size = fire.area.iloc[0] / 1e4
    if size > 200000:
        raise SystemExit(f"The boundary covers {size:,.0f} ha; this workflow is meant for single fires (up to 200,000 ha).")
    pad = max(1500, min(4000, .25 * np.sqrt(size * 1e4)))
    b = fire.total_bounds
    box = GeoBox.from_bbox((b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad), crs=fire.crs, resolution=src["res"])
    shape = (box.shape.y, box.shape.x)
    inside = ~geometry_mask(fire.geometry, shape, box.affine)
    near = ~geometry_mask(fire.buffer(300), shape, box.affine)        # a strip that may be burned beyond the line
    key = f"{fire.iloc[0].wkb_hex}|{start}|{end}|{a.window}|{src['collection']}"
    stamp = out / "input.txt"
    if stamp.exists() and stamp.read_text() != key:                   # other input: old stacks are not valid
        for f in out.glob("*_*.npz"):
            f.unlink()
    stamp.write_text(key)

    ll = fire.to_crs(4326).total_bounds
    day = dt.timedelta(days=1)
    pre = search(src, ll, start - a.window * day, start - day)
    post = search(src, ll, end + day, min(end + a.window * day, dt.date.today()))
    if not pre or not post:
        raise SystemExit("No images found before or after the fire. Try a larger --window.")
    before, n0, d0 = composite("before", src, pre, box, inside, out)
    after, n1, d1 = composite("after", src, post, box, inside, out)

    pre_nbr, raw = nbr(before), nbr(before) - nbr(after)
    # offset: change of similar vegetation outside the fire (season, haze), removed from the whole map
    ref = ~near & np.isfinite(raw) & (pre_nbr > .1)
    if ref.sum() < 500:
        raise SystemExit("Too few unburned reference pixels around the fire.")
    offset = float(np.median(raw[ref]))
    dnbr = raw - offset
    dnbr[(dnbr < -.55) | (dnbr > 1.35)] = np.nan                      # Key and Benson (2006): such values are errors, not burns
    rbr = dnbr / (pre_nbr + 1.001)
    sev = np.full(shape, np.nan)
    v = np.round(dnbr * 1000)
    for i, (_, lo, hi, _) in enumerate(CLASSES):
        sev[(v >= lo) & (v < hi)] = i

    px = src["res"] ** 2 / 1e4
    total = inside.sum()
    rows = [dict(zip(("class", "dNBR range", "area_ha", "share_percent"),
                     (k, "below -0.10" if i == 0 else "0.66 and above" if i == 5 else f"{lo / 1000:.2f} to {hi / 1000:.2f}",
                      (inside & (sev == i)).sum() * px, 100 * (inside & (sev == i)).sum() / total)))
            for i, (k, lo, hi, _) in enumerate(CLASSES)]
    gap = (inside & ~np.isfinite(sev)).sum()
    rows.append({"class": "No clear observation", "dNBR range": "", "area_ha": gap * px, "share_percent": 100 * gap / total})
    table = pd.DataFrame(rows)
    table.round(2).to_csv(out / "severity_table.csv", index=False)
    tags = dict(fire=name, start=str(start), end=str(end), before=", ".join(d0), after=", ".join(d1), offset=f"{offset:.4f}")
    write_tif(out / "dnbr.tif", dnbr, box, "float32", -9999, **tags)
    write_tif(out / "rbr.tif", rbr, box, "float32", -9999, **tags)
    write_tif(out / "severity_class.tif", sev, box, "uint8", 255, classes="; ".join(f"{i} {k[0]}" for i, k in enumerate(CLASSES)), **tags)

    burned = table.area_ha[2:6].sum()
    severe = table.area_ha[4:6].sum()
    fmt = lambda d: dt.date.fromisoformat(str(d)).strftime("%d %B %Y").lstrip("0")
    span = lambda d: fmt(d[0]) if len(d) == 1 else f"{fmt(d[0])} to {fmt(d[-1])}"
    when = fmt(start) if start == end else f"{fmt(start)} to {fmt(end)}"
    ref_out = float(np.mean(dnbr[ref] >= .1) * 100)
    summary = (f"Of {total * px:,.0f} ha inside the boundary, {burned:,.0f} ha ({100 * burned / (total * px):.0f}%) show a burn signal (dNBR of 0.10 or "
               f"more) and {severe:,.0f} ha ({100 * severe / (total * px):.0f}%) are moderate-high or high severity. The median dNBR inside the boundary "
               f"is {np.nanmedian(dnbr[inside]):.2f}. Outside it, {ref_out:.0f}% of the vegetated reference pixels also exceed 0.10, so differences of this size also occur without a burn or lie just beyond the line.")
    facts = dict(when=when, summary=fold(summary), d0=span(d0), d1=span(d1), text=[
        ("Method", [fold(f"Images: {src['name']} surface reflectance at {src['res']} m from an open STAC catalogue. Clouds, cloud shadows, snow and water were masked "
                         "with the quality band of the product; dark pixels were kept, because fresh burns are often classed as dark. For each pixel, "
                         "the mean of the two clear looks nearest to the fire was used, before and after."),
                    fold("Dates used before: " + ", ".join(d0) + ". Dates used after: " + ", ".join(d1) + "."),
                    fold("NBR = (NIR - SWIR2) / (NIR + SWIR2); dNBR = NBR before - NBR after. The median change of vegetated pixels more than 300 m "
                         f"outside the boundary ({offset:+.3f}) was subtracted, to remove seasonal change. Classes use the dNBR limits of Key and Benson (2006). "
                         "The relative index RBR (Parks et al., 2014) is saved as a raster, with dNBR in reflectance units (not multiplied by 1000).")]),
        ("Limits", [fold("The class limits were developed in North America for Landsat 5 and 7 and have not been calibrated with field plots in Pakistan. Read the classes as degrees "
                         "of spectral change, not as measured tree death."),
                    fold("No terrain illumination correction was applied. On steep slopes, a difference in sun position between the dates can change dNBR."),
                    fold("Grass and shrub recover quickly after rain. Late images underestimate severity there. Ploughing, harvest and drying can look like a burn."),
                    fold("The result depends on the boundary supplied. Burned ground outside the line is not counted."),
                    fold("Field check: compare a sample of each class with plots (for example the Composite Burn Index) before using the areas in decisions.")]),
        ("References", [fold("Key, C.H., Benson, N.C., 2006. Landscape assessment. In: FIREMON: Fire Effects Monitoring and Inventory System. USDA Forest "
                             "Service, General Technical Report RMRS-GTR-164-CD."),
                        fold("Parks, S.A., Dillon, G.K., Miller, C., 2014. A new metric for quantifying burn severity: the Relativized Burn Ratio. "
                             "Remote Sensing 6, 1827-1844."),
                        fold("Contains modified Copernicus Sentinel data." if src is S2 else "Landsat images courtesy of the U.S. Geological Survey.")])])
    report(out / "report.pdf", a.author, name, src, fire, box, before, after, sev, np.where(np.isfinite(dnbr), dnbr, np.nan), table, facts)
    print(table.round(1).to_string(index=False))
    print(f"offset {offset:+.3f}; reference pixels above 0.10: {ref_out:.1f}%")
    print(f"Report: {out / 'report.pdf'}")


if __name__ == "__main__":
    code = 0
    try:
        main()
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) or e.code is None else 1
        if isinstance(e.code, str):
            print(e.code, file=sys.stderr)
    except Exception:
        traceback.print_exc()
        code = 1
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code or 0)            # end without waiting for the reader threads (same lock-up)
