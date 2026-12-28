"""Copy the existing inputs into the project (district and tehsil layers, elevation, land cover, FIRMS archive cut to the Division box).

Resumable: outputs that exist are skipped. Source files are only read.
"""
import shutil

import common as c

c.setup_gdal()
import pandas as pd
from tqdm import tqdm


def main():
    src = c.source_paths()
    (c.RAW / "boundaries").mkdir(parents=True, exist_ok=True)
    (c.RAW / "landcover").mkdir(parents=True, exist_ok=True)
    c.FIRMS.mkdir(parents=True, exist_ok=True)
    for layer in ("districts", "tehsils"):
        for ext in (".shp", ".shx", ".dbf", ".prj", ".cpg"):
            shutil.copy2(src[layer].with_suffix(ext), c.RAW / "boundaries" / f"malakand_{layer}{ext}")
    dem = c.RAW / "elevation" / "elevation_100m.tif"
    if not dem.exists():
        dem.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src["elevation"], dem)
    lc = c.RAW / "landcover" / "worldcover_2021_10m.tif"
    if not lc.exists():
        shutil.copy2(src["worldcover"], lc)

    w, s, e, n = c.BOX
    jobs = [(name, f) for name, v in c.SENSORS.items() if v["folder"]
            for f in sorted((src["firms_archive"] / v["folder"]).glob("*/*_Pakistan.csv"))]
    parts = {}
    record = {}
    todo = [x for x in jobs if not (c.FIRMS / f"archive_{x[0]}.csv").exists()]
    for name, f in tqdm(todo, desc="FIRMS archive files"):
        d = pd.read_csv(f, low_memory=False)
        record.setdefault(name, []).append((d.acq_date.min(), d.acq_date.max()))
        d = d[d.longitude.between(w, e) & d.latitude.between(s, n)]
        parts.setdefault(name, []).append(d)
    for name, p in parts.items():
        d = pd.concat(p, ignore_index=True)
        d.to_csv(c.FIRMS / f"archive_{name}.csv", index=False)
        lo, hi = min(r[0] for r in record[name]), max(r[1] for r in record[name])
        c.log(f"{name}: {len(d)} archive detections in the box; national record {lo} to {hi}", "collect")

    # interim 2025 and 2026 files (they do not cover the far west of the Division; replaced by step 02)
    for name, v in c.SENSORS.items():
        out = c.FIRMS / f"interim_{name}.csv"
        if v["folder"] and not out.exists():
            d = pd.concat([pd.read_csv(f, low_memory=False)
                           for f in sorted((src["firms_archive"] / "api").glob(f"{v['folder']}_*.csv"))])
            d[d.longitude.between(w, e) & d.latitude.between(s, n)].to_csv(out, index=False)


if __name__ == "__main__":
    main()
