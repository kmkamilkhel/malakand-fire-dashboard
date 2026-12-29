"""Footprint of every fire event (union of its VIIRS S-NPP pixels) and a first cross-check with MODIS burned area.

Output: outputs/burn_check/footprints.gpkg and footprints.csv
"""
import common as c

c.setup_gdal()
import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.sparse.csgraph import connected_components
from scipy.spatial.distance import cdist

OUT = c.ROOT / "outputs" / "burn_check"
UTM = 32643                 # one projection for the whole Division
HOP, EDGE = 1000, 190       # metres: largest step between pixels of one fire; margin for position error (half a pixel)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    e = pd.read_csv(c.RAW / "fire_events" / "events.csv")
    d = pd.read_parquet(c.PROCESSED / "detections.parquet")
    d = d[d.sensor == "S-NPP"].reset_index(drop=True)
    p = gpd.GeoSeries(gpd.points_from_xy(d.longitude, d.latitude), crs=4326).to_crs(UTM)
    xy, day = np.c_[p.x, p.y], pd.to_datetime(d.acq_date)
    ig = gpd.GeoSeries(gpd.points_from_xy(e.ign_lon, e.ign_lat), crs=4326).to_crs(UTM)
    shapes, rows = [], []
    for i, r in e.iterrows():
        k = np.flatnonzero((day >= r.start_date) & (day <= r.end_date))
        k = k[np.hypot(*(xy[k] - [ig.x[i], ig.y[i]]).T) < 15000]
        near = np.hypot(*(xy[k] - [ig.x[i], ig.y[i]]).T) if len(k) else np.array([9e9])
        if near.min() > 1500:
            rows.append(dict(fire_id=r.fire_id, linked=0)), shapes.append(None)
            continue
        lab = connected_components(cdist(xy[k], xy[k]) <= HOP)[1]
        k = k[lab == lab[near.argmin()]]
        w, h = d.scan.values[k] * 500, d.track.values[k] * 500
        box = shapely.box(xy[k, 0] - w, xy[k, 1] - h, xy[k, 0] + w, xy[k, 1] + h)
        shapes.append(shapely.union_all(shapely.buffer(box, EDGE)))
        lc = d.lc.values[k]
        rows.append(dict(fire_id=r.fire_id, linked=len(k), lc=int(np.bincount(lc).argmax()), elevation=float(d.elevation.values[k].mean()),
                         high_or_nominal=int((d.conf.values[k] > 0).sum())))
    g = gpd.GeoDataFrame(e.merge(pd.DataFrame(rows), on="fire_id"), geometry=shapes, crs=UTM)
    g["footprint_ha"] = g.area / 1e4
    s = g.dropna(subset="linked")[g.linked > 0].reset_index(drop=True)

    # footprints that share ground and time
    a, b = s.sindex.query(s.geometry, predicate="intersects")
    t0, t1 = pd.to_datetime(s.start_date).values, pd.to_datetime(s.end_date).values
    ok = (a != b) & (t0[a] <= t1[b] + np.timedelta64(2, "D")) & (t0[b] <= t1[a] + np.timedelta64(2, "D"))
    s["group"] = connected_components(pd.crosstab(pd.Categorical(a[ok], range(len(s))), pd.Categorical(b[ok], range(len(s))), dropna=False).values)[1]

    # MODIS burned area pixel in the footprint, burned between 8 days before the start and 30 days after the end
    m = pd.read_parquet(c.PROCESSED / "burned_pixels.parquet")
    mg = gpd.GeoSeries(gpd.points_from_xy(m.longitude, m.latitude), crs=4326).to_crs(UTM).buffer(232, cap_style="square")
    md = pd.to_datetime(m.month.str[:4] + "-01-01") + pd.to_timedelta(m.burn_doy - 1, "D")
    i, j = s.sindex.query(mg, predicate="intersects")
    ok = (md.values[i] >= t0[j] - np.timedelta64(8, "D")) & (md.values[i] <= t1[j] + np.timedelta64(30, "D"))
    s["mcd64a1"] = np.isin(np.arange(len(s)), j[ok])
    s.to_file(OUT / "footprints.gpkg", driver="GPKG")
    s.drop(columns="geometry").to_csv(OUT / "footprints.csv", index=False)
    print(f"{len(s)} of {len(e)} events have linked pixels; {s.group.nunique()} separate places after joining events that overlap")
    print("linked pixels / listed pixels, median:", round((s.linked / s.n_pixels).median(), 2))
    s["size"] = pd.cut(s.area_km2, [0, .5, 1, 2, 99], labels=["below 0.5", "0.5 to 1", "1 to 2", "above 2"])
    print(s.groupby("size", observed=True).agg(fires=("mcd64a1", "size"), with_mcd64a1=("mcd64a1", "sum"), percent=("mcd64a1", lambda v: round(100 * v.mean()))))


if __name__ == "__main__":
    main()
