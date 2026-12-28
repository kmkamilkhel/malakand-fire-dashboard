"""Build the dashboard data: detections with district and land cover, district outlines and the land-cover picture.

Output goes to dashboard/data/ as plain .js files and two pictures, so the page opens without a server.
"""
import json
import time

import common as c

c.setup_gdal()
import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import shapely
from PIL import Image
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.transform import from_origin
from rasterio.warp import reproject
from tqdm import tqdm

# ESA WorldCover classes: name and official colour
CLASSES = {10: ("Tree cover", "#006400"), 20: ("Shrubland", "#ffbb22"), 30: ("Grassland", "#ffff4c"),
           40: ("Cropland", "#f096ff"), 50: ("Built-up", "#fa0000"), 60: ("Bare or sparse", "#b4b4b4"),
           70: ("Snow and ice", "#f0f0f0"), 80: ("Water", "#0064c8"), 90: ("Wetland", "#0096a0"),
           95: ("Mangroves", "#00cf75"), 100: ("Moss and lichen", "#fae6a0")}
CODES = np.array(list(CLASSES))
REFERENCE_TOTAL = 5263     # VIIRS S-NPP, 2012 to 2024, nominal and high confidence (earlier independent count)
BURN_PIXEL_KM = 0.463312716528
ZONES = [900, 1700, 3300]  # upper limits of the first three elevation zones, metres


def confidence_level(d, name):
    """0 low, 1 nominal, 2 high. MODIS percent uses the FIRMS limits 30 and 80."""
    if name == "MODIS":
        p = pd.to_numeric(d.confidence, errors="raise")
        return np.select([p < 30, p < 80], [0, 1], 2)
    lev = d.confidence.astype(str).str.lower().str[0].map({"l": 0, "n": 1, "h": 2})
    if lev.isna().any():
        raise ValueError(f"unknown confidence value in {name}")
    return lev.astype(int).values


def load_sensor(name, v, complete):
    parts = []
    if (c.FIRMS / f"archive_{name}.csv").exists():
        d = pd.read_csv(c.FIRMS / f"archive_{name}.csv", low_memory=False)
        parts.append(d[d.acq_date < v["start"]].assign(nrt=False))
    if complete:
        files = [c.CHUNKS / f for f in complete["pieces"] if f.startswith(v["api"] + "_")]
        av = pd.read_csv(c.FIRMS / "data_availability.csv").set_index("data_id")
        sp_end = av.max_date.get(f"{v['api']}_SP", "")
        for f in files:
            d = pd.read_csv(f)
            nrt = "_NRT_" in f.name
            d = d[(d.acq_date >= v["start"]) & ((d.acq_date > sp_end) if nrt else True)]
            if len(d):
                parts.append(d.assign(nrt=nrt))
    elif (c.FIRMS / f"interim_{name}.csv").exists():
        d = pd.read_csv(c.FIRMS / f"interim_{name}.csv", low_memory=False)
        parts.append(d.assign(nrt=d.version.astype(str).str.contains("NRT")))
    if not parts:
        return None
    d = pd.concat(parts, ignore_index=True)
    d["sensor"] = name
    d["conf"] = confidence_level(d, name)
    d["type"] = d["type"] if "type" in d else np.nan
    n = len(d)
    d = d.drop_duplicates(["latitude", "longitude", "acq_date", "acq_time", "satellite"])
    if len(d) < n:
        print(f"{name}: {n - len(d)} duplicate rows removed")
    return d


def read_cover():
    with rasterio.open(c.RAW / "landcover" / "worldcover_2021_10m.tif") as r:
        return r.read(1), r.transform, r.crs


def footprint_cover(g, cover):
    """Main land-cover class and its share inside each pixel footprint (scan by track, from FIRMS)."""
    a, t, crs = cover
    q = g.to_crs(crs).geometry
    col = np.floor((q.x.values - t.c) / t.a).astype(int)
    row = np.floor((q.y.values - t.f) / t.e).astype(int)
    hw = np.maximum(1, np.rint(g.scan.values * 1000 / t.a / 2)).astype(int)
    hh = np.maximum(1, np.rint(g.track.values * 1000 / t.a / 2)).astype(int)
    main, share = np.zeros(len(g), int), np.zeros(len(g), int)
    for i in tqdm(range(len(g)), desc="Land cover per detection"):
        w = a[max(0, row[i] - hh[i]):row[i] + hh[i] + 1, max(0, col[i] - hw[i]):col[i] + hw[i] + 1]
        cnt = np.bincount(w.ravel(), minlength=256)[CODES]
        if cnt.sum():
            k = cnt.argmax()
            main[i], share[i] = CODES[k], round(100 * cnt[k] / cnt.sum())
    return main, share


def cover_picture(outline, cover):
    """WorldCover as a transparent PNG in web Mercator, about 150 m per pixel, cut to the Division."""
    a, t, crs = cover
    res = 150 / np.cos(np.radians(35.5))      # web Mercator metres per 150 m on the ground
    x0, y0, x1, y1 = outline.to_crs(3857).total_bounds
    w, h = int(np.ceil((x1 - x0) / res)), int(np.ceil((y1 - y0) / res))
    tt = from_origin(x0, y1, res, res)
    m = np.full((h, w), 255, "uint8")
    reproject(a, m, src_transform=t, src_crs=crs, src_nodata=255, dst_transform=tt, dst_crs="EPSG:3857",
              dst_nodata=255, resampling=Resampling.mode, num_threads=4)
    outside = geometry_mask(outline.to_crs(3857).geometry, (h, w), tt)
    rgba = np.zeros((h, w, 4), "uint8")
    for code, (_, colour) in CLASSES.items():
        rgba[m == code] = [int(colour[i:i + 2], 16) for i in (1, 3, 5)] + [255]
    rgba[outside] = 0
    Image.fromarray(rgba).quantize(32).save(c.WEB / "data" / "cover.png", optimize=True)
    ll = gpd.GeoSeries(gpd.points_from_xy([x0, x0 + w * res], [y1 - h * res, y1]), crs=3857).to_crs(4326)
    return ("data/cover.png", [[ll.y[0], ll.x[0]], [ll.y[1], ll.x[1]]], set(np.unique(m[~outside]).tolist()))


def sample_elevation(g):
    with rasterio.open(c.RAW / "elevation" / "elevation_100m.tif") as r:
        q = g.to_crs(r.crs).geometry
        return np.array([v[0] for v in r.sample(zip(q.x, q.y))])


def elevation(g, dist):
    """Elevation at each pixel centre, terrain picture, zone areas and a south to north profile."""
    with rasterio.open(c.RAW / "elevation" / "elevation_100m.tif") as r:
        z, t, crs = r.read(1), r.transform, r.crs
    at = sample_elevation(g)
    inside = ~geometry_mask(dist.to_crs(crs).geometry, z.shape, t)
    zone = np.digitize(z, ZONES)
    area = [round(float((inside & (zone == k)).sum() * t.a * -t.e / 1e6), 1) for k in range(4)]   # equal-area grid

    m = np.ma.masked_array(z, ~inside)
    profile = []
    for part in np.array_split(np.arange(z.shape[0])[inside.any(1)][::-1], 200):
        v = m[part].compressed()
        profile.append([int(np.median(v)), int(v.max())])

    x0, y0, x1, y1 = dist.to_crs(3857).total_bounds
    res = 180 / np.cos(np.radians(35.5))
    with rasterio.open(c.RAW / "elevation" / "elevation_100m.tif") as r:      # largest box that has data
        b = gpd.GeoSeries(shapely.box(*r.bounds).segmentize(5000), crs=crs).to_crs(3857).iloc[0]
    pad = 9000
    while pad and not b.covers(shapely.box(x0 - pad, y0 - pad, x1 + pad, y1 + pad)):
        pad -= 500
    x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
    w, h = int((x1 - x0) / res), int((y1 - y0) / res)
    e = np.full((h, w), np.nan, "float32")
    reproject(z, e, src_transform=t, src_crs=crs, dst_transform=from_origin(x0, y1, res, res), dst_crs="EPSG:3857",
              src_nodata=np.nan, dst_nodata=np.nan, resampling=Resampling.bilinear, num_threads=4)
    e = np.where(np.isfinite(e), e, np.nanmin(e))
    gy, gx = np.gradient(e, 180.0)
    slope, aspect = np.arctan(1.2 * np.hypot(gx, gy)), np.arctan2(gy, -gx)
    alt, az = np.radians(45), np.radians(135)         # light from the north-west
    shade = np.clip(np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect), 0, 1)
    tint = np.stack([np.interp(e, [300, 1700, 3300, 5000, 7600], v) for v in
                     ([222, 232, 236, 240, 250], [228, 230, 230, 240, 251], [214, 214, 222, 242, 253])], -1)
    pic = np.clip(tint * (0.52 + 0.62 * shade[..., None]), 0, 255).astype("uint8")
    Image.fromarray(pic).save(c.WEB / "data" / "terrain.jpg", quality=72, optimize=True)
    ll = gpd.GeoSeries(gpd.points_from_xy([x0, x0 + w * res], [y1 - h * res, y1]), crs=3857).to_crs(4326)
    return at, dict(zoneArea=area, profile=profile, terrain="data/terrain.jpg",
                    terrainBounds=[[ll.y[0], ll.x[0]], [ll.y[1], ll.x[1]]])


def burned_area(dist, teh, cover):
    """Burned 500 m pixels (MCD64A1) inside the Division, with the same attributes as the detections."""
    d = pd.read_csv(c.RAW / "burned_area" / "burned_pixels_box.csv")
    g = gpd.GeoDataFrame(d, geometry=gpd.points_from_xy(d.longitude, d.latitude), crs=4326)
    g = g.sjoin(teh[["tehsil", "district", "geometry"]], predicate="within").rename(columns={"index_right": "ti"})
    g["scan"] = g["track"] = BURN_PIXEL_KM
    g["lc"], g["lc_share"] = footprint_cover(g, cover)
    g["elevation"] = sample_elevation(g)
    g = g.sort_values(["month", "latitude"]).reset_index(drop=True)
    g.drop(columns=["geometry", "ti", "scan", "track"]).to_parquet(c.PROCESSED / "burned_pixels.parquet", index=False)
    names = dist.district.tolist()
    ym = g.month.str.split("-", expand=True).astype(int)
    first, last = (c.RAW / "burned_area" / "range.txt").read_text().split()
    write_js("burned", dict(n=len(g), km2=round(BURN_PIXEL_KM ** 2, 6), first=first, last=last,
        x=g.longitude.round(4).tolist(), y=g.latitude.round(4).tolist(), a=ym[0].tolist(), m=(ym[1] - 1).tolist(),
        b=g.burn_doy.astype(int).tolist(), r=[names.index(k) for k in g.district], h=g.ti.astype(int).tolist(),
        l=g.lc.astype(int).tolist(), e=g.elevation.round().astype(int).tolist()))


def fire_events(dist, teh):
    d = pd.read_csv(c.RAW / "fire_events" / "events.csv")
    d["elevation"] = sample_elevation(gpd.GeoDataFrame(d, geometry=gpd.points_from_xy(d.ign_lon, d.ign_lat), crs=4326))
    names, keys = dist.district.tolist(), list(zip(teh.district, teh.tehsil))
    # result of the burn check (05c): 0 not checked or no clear image, 1 burn seen, 2 no burn seen; changed share in %; image source
    d["burn"], d["share"], d["image"] = 0, 0, 0
    checked = c.ROOT / "outputs" / "burn_check" / "burn_check_fires.csv"
    if checked.exists():
        k = pd.read_csv(checked).set_index("fire_id").reindex(d.fire_id)
        d["burn"] = k.result.map({"Burn seen": 1, "No burn seen": 2}).fillna(0).astype(int).values
        d["share"] = (100 * k.share10).fillna(0).round().astype(int).values
        d["image"] = (k.sensor == "Landsat").astype(int).values
    else:
        print("No burn check result found: the page shows the fire events as not checked")
    write_js("events", [[a, b, round(x, 4), round(y, 4), names.index(k), keys.index((k, t)), round(s, 2), int(n), int(q), int(e), int(u), int(v), int(w)]
                        for a, b, x, y, k, t, s, n, q, e, u, v, w in zip(d.start_date, d.end_date, d.ign_lon, d.ign_lat, d.district,
                                                                         d.tehsil, d.area_km2, d.duration_days, d.quality_flag, d.elevation,
                                                                         d.burn, d.share, d.image)])


def write_js(name, obj):
    f = c.WEB / "data" / f"{name}.js"
    f.write_text(f"window.{name.upper()}={json.dumps(obj, separators=(',', ':'), allow_nan=False)};\n", encoding="utf8")
    print(f"{f.name}: {f.stat().st_size / 1e6:.2f} MB")


def main():
    (c.WEB / "data").mkdir(parents=True, exist_ok=True)
    done = c.FIRMS / "fetch_complete.json"
    complete = json.loads(done.read_text(encoding="utf8")) if done.exists() else None
    dist = gpd.read_file(c.RAW / "boundaries" / "malakand_districts.shp").sort_values("district").reset_index(drop=True)

    sets = [x for x in (load_sensor(n, v, complete) for n, v in c.SENSORS.items()) if x is not None]
    d = pd.concat(sets, ignore_index=True)
    g = gpd.GeoDataFrame(d, geometry=gpd.points_from_xy(d.longitude, d.latitude), crs=4326)
    g = g.sjoin(dist[["district", "geometry"]], predicate="within").rename(columns={"index_right": "di"})
    teh = gpd.read_file(c.RAW / "boundaries" / "malakand_tehsils.shp").sort_values(["district", "tehsil"]).reset_index(drop=True)
    g = g.sjoin(teh[["tehsil", "geometry"]], predicate="within", how="left").rename(columns={"index_right": "ti"})
    if g.ti.isna().any() or g.index.duplicated().any() or (teh.district.values[g.ti.astype(int)] != g.district).any():
        raise SystemExit("Tehsil and district assignment do not agree.")
    other = g["type"].notna() & (g["type"] != 0)     # static land source, offshore or volcano
    print(f"{int(other.sum())} detections of a non-vegetation type removed")
    g = g[~other].sort_values(["sensor", "acq_date", "acq_time"]).reset_index(drop=True)

    old = g[(g.sensor == "S-NPP") & (g.acq_date < "2025") & (g.conf > 0)]
    print(f"Check: {len(old)} detections (reference {REFERENCE_TOTAL})")
    if len(old) != REFERENCE_TOTAL:
        raise SystemExit("The archive no longer reproduces the reference total.")

    cover = read_cover()
    g["lc"], g["lc_share"] = footprint_cover(g, cover)
    g["elevation"], terrain = elevation(g, dist)
    c.PROCESSED.mkdir(parents=True, exist_ok=True)
    keep = ["sensor", "satellite", "acq_date", "acq_time", "latitude", "longitude", "district", "conf", "frp",
            "daynight", "scan", "track", "nrt", "lc", "lc_share", "tehsil", "elevation", "confidence", "type", "version"]
    g["confidence"], g["version"] = g.confidence.astype(str), g.version.astype(str)
    g[keep].to_parquet(c.PROCESSED / "detections.parquet", index=False)

    names = [s for s in c.SENSORS if s in set(g.sensor)]
    av = pd.read_csv(c.FIRMS / "data_availability.csv").set_index("data_id") if complete else None
    sensors = []
    for s in names:
        x, src = g[g.sensor == s], c.SENSORS[s]["api"]
        last = max(av.max_date.get(f"{src}_{k}", "") for k in ("SP", "NRT")) if complete else None
        sensors.append(dict(name=s, first=x.acq_date.min(), lastDetection=x.acq_date.max(), lastData=last))
    day0 = pd.Timestamp("2000-01-01")
    write_js("fires", dict(
        n=len(g), sensors=sensors, day0="2000-01-01",
        s=g.sensor.map(names.index).tolist(), x=g.longitude.round(4).tolist(), y=g.latitude.round(4).tolist(),
        d=(pd.to_datetime(g.acq_date) - day0).dt.days.tolist(), t=g.acq_time.astype(int).tolist(),
        r=g.di.astype(int).tolist(), c=g.conf.astype(int).tolist(), l=g.lc.astype(int).tolist(),
        q=g.lc_share.astype(int).tolist(), f=g.frp.round(1).tolist(),
        k=(g.daynight == "D").astype(int).tolist(), p=g.nrt.astype(int).tolist(),
        h=g.ti.astype(int).tolist(), e=g.elevation.round().astype(int).tolist()))

    simple = dist.copy()
    simple["geometry"] = shapely.set_precision(shapely.coverage_simplify(dist.geometry.values, 0.002), 1e-4)
    around = shapely.box(69, 32, 76, 39).difference(shapely.union_all(simple.geometry.values))
    present = sorted(set(g.lc) - {0})
    img, bounds, mapped = cover_picture(dist, cover)
    write_js("layers", dict(
        built=time.strftime("%Y-%m-%d"), complete=bool(complete), fetched=complete["date"] if complete else None,
        districts=dist.district.tolist(), area=dist.area_km2.round(1).tolist(),
        outline=json.loads(simple[["district", "geometry"]].to_json()),
        outside=shapely.geometry.mapping(around),
        classes=[dict(code=int(k), name=v[0], colour=v[1], fires=k in present) for k, v in CLASSES.items() if k in mapped or k in present],
        cover=img, coverBounds=bounds,
        tehsils=[dict(name=n, d=dist.district.tolist().index(k), area=round(a, 1)) for n, k, a in zip(teh.tehsil, teh.district, teh.area_km2)],
        zones=ZONES, **terrain))
    burned_area(dist, teh, cover)
    fire_events(dist, teh)
    print(g.groupby("sensor").agg(n=("conf", "size"), first=("acq_date", "min"), last=("acq_date", "max")))


if __name__ == "__main__":
    main()
