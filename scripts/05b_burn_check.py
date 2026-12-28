"""Does the ground change after a detected fire? Burn index (dNBR) of every fire footprint, compared with places without fire.

For each fire: Sentinel-2 (from 2018, where the archive has enough images; it has few for 2022) or Landsat images before and after it; dNBR minus the median change of the same land cover
around it; the same measure at up to five places without fire in the same images (same footprint shape, main land cover and
elevation; a 450 m circle where the full shape finds no room), and, for a random quarter of the fires, at the fire's own place one year earlier. Results: outputs/burn_check/<set>/<fire_id>.json. Resumable.

    python scripts/05b_burn_check.py [--part 0 --parts 4] [--ids id1,id2] [--set visits]
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
import traceback
import zlib

import burn_severity as b
import common as c
import geopandas as gpd
import numpy as np
import pandas as pd
import pystac_client
import rasterio
import shapely
from odc.geo.geobox import GeoBox
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.vrt import WarpedVRT
from scipy import ndimage

OUT = c.ROOT / "outputs" / "burn_check"
UTM = 32643
PAD, WINDOW, CONTROLS, ENOUGH = 5000, 60, 5, 4       # ENOUGH: Sentinel-2 images needed on each side, else Landsat
FAR = 1000                       # metres between a comparison place and any detection or burned pixel
DAY = dt.timedelta(days=1)
SKIP = [50, 70, 80]              # built-up, snow, water
RES = {b.S2["name"]: 40, b.LS["name"]: 30}      # metres; fire pixels are 375 m, and 40 m needs a quarter of the reading


def search(src, bounds, first, last):
    """As in burn_severity.py, but Landsat 7 is kept for the time without another Landsat (to April 2013)."""
    modifier = None
    if src is b.LS:
        import planetary_computer
        modifier = planetary_computer.sign_inplace
    q = {"eo:cloud_cover": {"lt": 80}}
    if src is b.LS:
        q["landsat:collection_category"] = {"in": ["T1"]}
    for t in range(4):
        try:
            items = list(pystac_client.Client.open(src["url"], modifier=modifier).search(
                collections=[src["collection"]], bbox=bounds, datetime=f"{first}/{last}", query=q).items())
            break
        except Exception:
            if t == 3:
                raise
            time.sleep(10 * (t + 1))
    return [i for i in items if i.properties["platform"] != "landsat-7" or i.datetime.date() < dt.date(2013, 6, 1)]


def local(name, box, how):
    with rasterio.open(c.RAW / name) as d, WarpedVRT(d, crs=str(box.crs), transform=box.affine, width=box.shape.x, height=box.shape.y, resampling=how) as v:
        return v.read(1)


def layer(src, items, box, band):
    """One band of one date, neighbouring scenes joined (first valid pixel)."""
    got = list(b.POOL.map(lambda i: b.read(i.assets[src["bands"][band]].href, box, band == "qa"), items))
    out = got[0].copy()
    for g in got[1:]:
        out = np.where(out > 0, out, g)
    return out


def composite(src, items, box, need):
    """NBR from the mean of the two clear looks nearest in time, as burn_severity.py does it. The cloud layer is read first and
    the bands only for clear dates. `items` start with the date nearest to the fire."""
    days = {}
    for i in items:
        days.setdefault(i.datetime.date().isoformat(), []).append(i)
    count, used = np.zeros((box.shape.y, box.shape.x), "int16"), []
    total = {k: np.zeros(count.shape, "float32") for k in ("nir", "swir")}
    for d, group in days.items():
        group = sorted(group, key=lambda i: i.id)
        qa = layer(src, group, box, "qa")
        if src is b.S2:
            info = {(i.assets[src["bands"][k]].extra_fields["raster:bands"][0]["scale"], i.assets[src["bands"][k]].extra_fields["raster:bands"][0]["offset"]) for i in group for k in total}
            if len(info) != 1:
                raise ValueError(f"Images with different scaling: {info}")
            (scale, offset), clear = info.pop(), np.isin(qa, [2, 4, 5, 7])
        else:
            scale, offset, clear = 0.0000275, -0.2, (qa > 1) & ((qa & 0b10111111) == 0)
        if clear[need].mean() < .4:
            continue
        new = {}
        for k in total:
            v = layer(src, group, box, k)
            new[k] = (v * scale + offset).astype("float32")
            clear = clear & (v > 0) & (new[k] > 0)
        if clear[need].mean() < .4:
            continue
        more = clear & (count < 2)
        for k in total:
            total[k][more] += new[k][more]
        count += clear
        used.append(d)
        if (count[need] >= 2).mean() >= .98 or len(used) == 6:
            break
    if not used:
        raise SystemExit("No clear image")
    out = np.full(count.shape, np.nan, "float32")
    ok = count > 0
    out[ok] = (total["nir"][ok] - total["swir"][ok]) / (total["nir"][ok] + total["swir"][ok])
    return out, sorted(used)


def images(src, bounds, start, end):
    return (search(src, bounds, start - WINDOW * DAY, start - DAY), search(src, bounds, end + DAY, min(end + WINDOW * DAY, dt.date.today())))


def change(src, found, box, need, away, cover):
    """dNBR of the whole picture, corrected for each land cover with its median change away from fires."""
    pre, post = found
    if not pre or not post:
        raise SystemExit("No images found")
    by_day = lambda x, back: sorted(x, key=lambda i: i.datetime.date(), reverse=back)
    n0, d0 = composite(src, by_day(pre, True), box, need)
    n1, d1 = composite(src, by_day(post, False), box, need)
    raw = n0 - n1
    ref = away & np.isfinite(raw)
    if ref.sum() < 500:
        raise SystemExit("No clear reference ground")
    out = raw - np.median(raw[ref])
    for k in np.unique(cover):
        m = ref & (cover == k)
        if m.sum() >= 500:
            out[cover == k] = raw[cover == k] - np.median(raw[m])
    out[(out < -.55) | (out > 1.35) | np.isin(cover, SKIP)] = np.nan
    return out, d0, d1


def measure(a, mask, land, res):
    v = a[mask & land]
    ok = np.isfinite(v)
    r = dict(clear=round(float(ok.mean()), 3) if len(v) else 0.0)
    if ok.sum() < 20:
        return r
    v = v[ok]
    lab, n = ndimage.label(np.where(mask & land, np.nan_to_num(a, nan=-9), -9) >= .1)
    r.update(median=round(float(np.median(v)), 4), p90=round(float(np.percentile(v, 90)), 4), share10=round(float((v >= .1).mean()), 4),
             share27=round(float((v >= .27).mean()), 4), patch_ha=round(float(np.bincount(lab.ravel())[1:].max() * res ** 2 / 1e4) if n else 0.0, 2))
    return r


def one(f, det, burned, folder):
    start, end = dt.date.fromisoformat(f.start_date), dt.date.fromisoformat(f.end_date)
    bounds = gpd.GeoSeries([f.geometry], crs=UTM).to_crs(4326).total_bounds.tolist()
    src, found = b.LS, None
    if start >= dt.date(2018, 3, 1):
        found = images(b.S2, bounds, start, end)
        if min(map(len, found)) >= ENOUGH:
            src = b.S2
    if src is b.LS:
        found = images(b.LS, bounds, start, end)
    res = RES[src["name"]]
    x0, y0, x1, y1 = f.geometry.bounds
    box = GeoBox.from_bbox((x0 - PAD, y0 - PAD, x1 + PAD, y1 + PAD), crs=f"EPSG:{UTM}", resolution=res)
    shape, tr = (box.shape.y, box.shape.x), box.affine
    burn = lambda geoms: ~geometry_mask(geoms, shape, tr) if len(geoms) else np.zeros(shape, bool)
    fire = burn([f.geometry])
    cover = local("landcover/worldcover_2021_10m.tif", box, Resampling.nearest)
    z = local("elevation/elevation_100m.tif", box, Resampling.bilinear)
    land = ~np.isin(cover, SKIP) & (cover > 0)

    def dirty(first, last):
        """Ground near any detection (all sensors) or burned pixel in the given time."""
        view = shapely.box(*box.extent.boundingbox).buffer(3000)
        g = [q.geometry[(q.day >= pd.Timestamp(first)) & (q.day <= pd.Timestamp(last)) & q.intersects(view)].buffer(FAR) for q in (det, burned)]
        return burn(list(g[0]) + list(g[1]))

    hot = dirty(start - 90 * DAY, end + WINDOW * DAY)
    away = ~hot & ~burn([f.geometry.buffer(300)])
    main = np.bincount(cover[fire & land]).argmax() if (fire & land).any() else 0
    alt = float(np.mean(z[fire]))
    rng = np.random.default_rng(zlib.crc32(f.fire_id.encode()))

    def places(shape_mask):
        spots, used = [], fire.copy()
        rows, cols = np.where(shape_mask)
        for _ in range(3000):
            dy, dx = rng.integers(-rows.min(), shape[0] - rows.max()), rng.integers(-cols.min(), shape[1] - cols.max())
            r, k = rows + dy, cols + dx
            if used[r, k].any() or not away[r, k].all() or abs(z[r, k].mean() - alt) > 300 or not land[r, k].any():
                continue
            if np.bincount(cover[r, k][land[r, k]]).argmax() != main:
                continue
            m = np.zeros(shape, bool)
            m[r, k] = True
            used |= m
            spots.append(m)
            if len(spots) == CONTROLS:
                break
        return spots

    spots, kind = places(fire), "same shape"
    if len(spots) < 3:
        small = places(burn([shapely.Point((x0 + x1) / 2, (y0 + y1) / 2).buffer(450)]))
        if len(small) > len(spots):
            spots, kind = small, "circle"
    need = np.any([fire] + spots, 0)
    rec = dict(fire_id=f.fire_id, sensor=src["name"], main_cover=int(main), images=[len(x) for x in found], control_shape=kind, controls=[])
    try:
        a, d0, d1 = change(src, found, box, need, away, cover)
        rec.update(before=d0, after=d1, fire=measure(a, fire, land, res), controls=[measure(a, m, land, res) for m in spots],
                   days_after=(dt.date.fromisoformat(d1[0]) - end).days)
        with rasterio.open(folder / f"{f.fire_id}.tif", "w", driver="GTiff", height=shape[0], width=shape[1], count=1, dtype="int16", nodata=-32768,
                           crs=str(box.crs), transform=tr, compress="deflate", predictor=2) as t:
            t.write(np.where(np.isfinite(a), np.round(a * 1000), -32768).astype("int16"), 1)
    except SystemExit as e:
        if "could not be read" in str(e):
            raise
        rec["none"] = str(e)
    # the same ground one year earlier, when it had no detection: a test of false signals, for a random quarter of the fires
    if zlib.crc32(f.fire_id.encode()) % 4:
        return rec | dict(past_none="not tested")
    s0, e0 = start - 365 * DAY, end - 365 * DAY
    past = dirty(s0 - 60 * DAY, e0 + WINDOW * DAY)
    if (past & fire).any():
        rec["past_none"] = "fire nearby a year earlier"
    elif src is b.S2 and s0 < dt.date(2018, 3, 1):
        rec["past_none"] = "before Sentinel-2 archive"
    else:
        try:
            a, d0, d1 = change(src, images(src, bounds, s0, e0), box, fire, ~past & away, cover)
            rec.update(past=measure(a, fire, land, res), past_before=d0, past_after=d1)
        except SystemExit as e:
            if "could not be read" in str(e):
                raise
            rec["past_none"] = str(e)
    return rec


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--part", type=int, default=0), p.add_argument("--parts", type=int, default=1), p.add_argument("--ids", default="")
    p.add_argument("--set", choices=["fires", "visits"], default="fires")
    a = p.parse_args()
    folder = OUT / a.set
    folder.mkdir(parents=True, exist_ok=True)
    g = gpd.read_file(OUT / ("footprints.gpkg" if a.set == "fires" else "visits.gpkg"))
    g = g[g.fire_id.isin(a.ids.split(","))] if a.ids else g
    g = g.sample(frac=1, random_state=1).iloc[a.part::a.parts]          # random order, so a part result is not biased
    d = pd.read_parquet(c.PROCESSED / "detections.parquet")
    det = gpd.GeoDataFrame(dict(day=pd.to_datetime(d.acq_date)), geometry=gpd.points_from_xy(d.longitude, d.latitude), crs=4326).to_crs(UTM)
    m = pd.read_parquet(c.PROCESSED / "burned_pixels.parquet")
    burned = gpd.GeoDataFrame(dict(day=pd.to_datetime(m.month.str[:4] + "-01-01") + pd.to_timedelta(m.burn_doy - 1, "D")),
                              geometry=gpd.points_from_xy(m.longitude, m.latitude), crs=4326).to_crs(UTM)
    log = open(OUT / f"progress_{a.set}_{a.part}.log", "a", encoding="utf8")
    t0, new, failed = time.time(), 0, 0
    todo = [f for f in g.itertuples() if not (folder / f"{f.fire_id}.json").exists()]
    for f in todo:
        try:
            t = time.time()
            r = one(f, det, burned, folder)
            r["seconds"] = round(time.time() - t)
            q = folder / f"{f.fire_id}.json"
            q.with_suffix(".tmp").write_text(json.dumps(r)), q.with_suffix(".tmp").replace(q)
            new += 1
            what = r.get("none") or f"share {r['fire'].get('share10')}, controls {[k.get('share10') for k in r['controls']]}, past {r.get('past', {}).get('share10')}"
        except (Exception, SystemExit) as e:
            failed += 1
            what = f"FAILED {type(e).__name__}: {str(e)[:150]}"
            log.write(traceback.format_exc()[-800:] + "\n")
        n = new + failed
        log.write(f"{time.strftime('%H:%M:%S')} {n}/{len(todo)} {f.fire_id} {time.time() - t:.0f} s, about {(time.time() - t0) / n * (len(todo) - n) / 60:.0f} min left | {what}\n")
        log.flush()
    log.write(f"{time.strftime('%H:%M:%S')} finished: {new} new, {failed} failed\n"), log.close()
    return failed


if __name__ == "__main__":
    code = 1
    try:
        code = 1 if main() else 0
    except Exception:
        traceback.print_exc()
    sys.stdout.flush()
    os._exit(code)              # as in burn_severity.py: do not wait for the reader threads
