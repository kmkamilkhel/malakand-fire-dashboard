"""Burned area in the Division from MODIS MCD64A1 Collection 6.1 (500 m, monthly).

Reads the local archive (read only) and downloads the months after it from NASA LP DAAC with the user's Earthdata
login (.netrc in the home folder). One small table per month is saved, so the script can be stopped and restarted.
"""
import re
import sys
import time

import common as c

c.setup_gdal()
import numpy as np
import pandas as pd
import rasterio
import requests
from pyproj import Transformer
from rasterio.windows import from_bounds
from tqdm import tqdm

TILES = ("h23v05", "h24v05")
CMR = "https://cmr.earthdata.nasa.gov/search/granules.json"
OUT = c.RAW / "burned_area"
SINU = "+proj=sinu +lon_0=0 +x_0=0 +y_0=0 +R=6371007.181 +units=m +no_defs"
NAME = re.compile(r"MCD64A1\.A(\d{4})(\d{3})\.(h\d\dv\d\d)\.061\.\d+\.hdf$")


def local_files():
    files = {}
    for root in (c.source_paths()["burned_area"], OUT / "hdf"):
        for f in root.rglob("MCD64A1*.hdf"):
            m = NAME.match(f.name)
            if m and m[3] in TILES:
                month = pd.Timestamp(int(m[1]), 1, 1) + pd.Timedelta(days=int(m[2]) - 1)
                files.setdefault(f"{month:%Y-%m}", {})[m[3]] = f
    return files


def download_new(files):
    if not files:
        raise SystemExit("No MCD64A1 files found. Put the archive from November 2000 in the burned_area folder first; this step adds new months only.")
    start = (pd.Period(max(files), "M") + 1).start_time
    r = requests.get(CMR, params=dict(short_name="MCD64A1", version="061", page_size=200, sort_key="start_date",
                                      temporal=f"{start:%Y-%m-%d}T00:00:00Z,", bounding_box=",".join(map(str, c.BOX))), timeout=60)
    r.raise_for_status()
    urls = [x["href"] for g in r.json()["feed"]["entry"] for x in g.get("links", [])
            if x["href"].startswith("https") and NAME.search(x["href"]) and NAME.search(x["href"])[3] in TILES]
    (OUT / "hdf").mkdir(parents=True, exist_ok=True)
    s = requests.Session()             # requests takes the Earthdata login from .netrc
    for u in tqdm(sorted(set(urls)), desc="New MCD64A1 files"):
        f = OUT / "hdf" / u.rsplit("/", 1)[1]
        if f.exists():
            continue
        r = s.get(u, timeout=180)
        if r.status_code != 200 or r.content[:4] != b"\x0e\x03\x13\x01":
            c.log(f"{f.name}: not downloaded (HTTP {r.status_code})", "burned_area")
            break
        f.with_suffix(".tmp").write_bytes(r.content)
        f.with_suffix(".tmp").replace(f)


def main():
    (OUT / "months").mkdir(parents=True, exist_ok=True)
    if "--local" not in sys.argv:
        download_new(local_files())
    files = local_files()
    expected = pd.period_range(min(files), max(files), freq="M").astype(str)
    bad = [m for m in expected if len(files.get(m, {})) != len(TILES)]
    if bad:
        c.log(f"months without both tiles: {bad}", "burned_area")
    fwd = Transformer.from_crs(4326, SINU, always_xy=True)
    back = Transformer.from_crs(SINU, 4326, always_xy=True)
    w, s, e, n = c.BOX
    gx, gy = np.meshgrid(np.linspace(w, e, 60), np.linspace(s, n, 60))
    x, y = fwd.transform(gx, gy)
    box = (x.min(), y.min(), x.max(), y.max())
    for month in tqdm(expected, desc="Months"):
        f = OUT / "months" / f"{month}.csv"
        if f.exists() or month in bad:
            continue
        rows, unmapped, total = [], 0, 0
        for tile, h in files[month].items():
            with rasterio.open(f'HDF4_EOS:EOS_GRID:"{h}":MOD_Grid_Monthly_500m_DB_BA:"Burn Date"') as r:
                b = r.bounds
                ov = (max(box[0], b.left), max(box[1], b.bottom), min(box[2], b.right), min(box[3], b.top))
                win = from_bounds(*ov, r.transform).round_offsets().round_lengths()
                a = r.read(1, window=win)
                t = r.window_transform(win)
            i, j = np.nonzero(a > 0)
            lon, lat = back.transform(t.c + (j + .5) * t.a, t.f + (i + .5) * t.e)
            rows.append(pd.DataFrame(dict(longitude=np.round(lon, 5), latitude=np.round(lat, 5), burn_doy=a[i, j])))
            unmapped += int((a == -1).sum())
            total += a.size
        d = pd.concat(rows, ignore_index=True)
        d["month"] = month
        d["unmapped_share_box"] = round(unmapped / total, 4)
        d.to_csv(f.with_suffix(".tmp"), index=False)
        f.with_suffix(".tmp").replace(f)
    done = sorted(p.stem for p in (OUT / "months").glob("*.csv"))
    parts = [pd.read_csv(OUT / "months" / f"{m}.csv") for m in done]
    d = pd.concat([p for p in parts if len(p)], ignore_index=True)
    d.to_csv(OUT / "burned_pixels_box.csv", index=False)
    (OUT / "range.txt").write_text(f"{done[0]} {done[-1]}", encoding="utf8")
    c.log(f"{len(done)} months, {done[0]} to {done[-1]}; {len(d)} burned pixels in the box", "burned_area")


if __name__ == "__main__":
    main()
