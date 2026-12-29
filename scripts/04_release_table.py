"""Cleaned fire detection table for release, with a data dictionary and README, in release/."""
import sys
import time

import common as c
import pandas as pd

VERSION = "1.0"
OUT = c.ROOT / "release" / f"malakand_fire_detections_v{VERSION}"
AUTHOR = "Kaleem Mehmood"
DOI = "10.5281/zenodo.25720078"      # a new version of the record needs its own DOI
FIELDS = [  # name, type, unit, meaning
    ("detection_id", "text", "", "Unique record name: sensor, date, time, latitude, longitude"),
    ("sensor", "text", "", "MODIS, VIIRS S-NPP, VIIRS NOAA-20 or VIIRS NOAA-21"),
    ("satellite", "text", "", "Satellite code or name as given by FIRMS"),
    ("date_utc", "date", "YYYY-MM-DD", "Acquisition date, UTC"),
    ("time_utc", "text", "HH:MM", "Acquisition time, UTC"),
    ("datetime_pkt", "text", "YYYY-MM-DD HH:MM", "Acquisition date and time in Pakistan Standard Time (UTC + 5 hours; daylight saving of 2002, 2008 and 2009 not applied)"),
    ("latitude", "number", "degrees, WGS 84", "Latitude of the pixel centre"),
    ("longitude", "number", "degrees, WGS 84", "Longitude of the pixel centre"),
    ("scan_km", "number", "km", "Pixel size across the track"),
    ("track_km", "number", "km", "Pixel size along the track"),
    ("day_night", "text", "", "D day, N night, as given by FIRMS"),
    ("frp_mw", "number", "MW", "Fire radiative power of the pixel"),
    ("confidence_firms", "text", "", "Original FIRMS value: percent for MODIS; l, n or h for VIIRS"),
    ("confidence_level", "text", "", "low, nominal or high. MODIS: below 30 low, 30 to 79 nominal, 80 and above high"),
    ("firms_type", "integer", "", "FIRMS hot spot type; 0 = presumed vegetation fire. Other types were removed"),
    ("firms_version", "text", "", "Version label as given by FIRMS; all MODIS records are Collection 6.1 whatever the label"),
    ("district", "text", "", "District that holds the pixel centre"),
    ("tehsil", "text", "", "Tehsil that holds the pixel centre"),
    ("elevation_m", "integer", "m", "Copernicus DEM GLO-30, 100 m mean, at the pixel centre"),
    ("land_cover", "text", "", "ESA WorldCover 2021 class that covers most of the pixel (scan by track)"),
    ("land_cover_share_pct", "integer", "percent", "Share of the pixel covered by that class"),
]


def main():
    if not (c.FIRMS / "fetch_complete.json").exists():
        sys.exit("Run 02_fetch_firms.py to the end first; the present 2025 and 2026 files do not cover the whole Division.")
    d = pd.read_parquet(c.PROCESSED / "detections.parquet")
    n_all = len(d)
    d = d[~d.nrt].reset_index(drop=True)          # standard processing only: near-real-time records change later
    if d.type.isna().any():
        sys.exit("Standard records without a type were found.")
    from importlib import import_module
    names = {k: v[0] for k, v in import_module("03_build_data").CLASSES.items()}
    hm = d.acq_time.astype(int).astype(str).str.zfill(4)
    when = pd.to_datetime(d.acq_date + " " + hm, format="%Y-%m-%d %H%M")
    sensor = d.sensor.where(d.sensor == "MODIS", "VIIRS " + d.sensor)
    t = pd.DataFrame({
        "detection_id": d.sensor + "_" + d.acq_date.str.replace("-", "") + "_" + hm + "_" + d.latitude.map("{:.5f}".format) + "_" + d.longitude.map("{:.5f}".format),
        "sensor": sensor, "satellite": d.satellite, "date_utc": d.acq_date, "time_utc": when.dt.strftime("%H:%M"),
        "datetime_pkt": (when + pd.Timedelta(hours=5)).dt.strftime("%Y-%m-%d %H:%M"),
        "latitude": d.latitude, "longitude": d.longitude, "scan_km": d.scan, "track_km": d.track, "day_night": d.daynight,
        "frp_mw": d.frp, "confidence_firms": d.confidence, "confidence_level": d.conf.map({0: "low", 1: "nominal", 2: "high"}),
        "firms_type": d.type.astype(int), "firms_version": d.version, "district": d.district, "tehsil": d.tehsil,
        "elevation_m": d.elevation.round().astype(int), "land_cover": d.lc.map(names), "land_cover_share_pct": d.lc_share})
    t = t.sort_values(["date_utc", "time_utc", "sensor", "latitude", "longitude"]).reset_index(drop=True)
    assert list(t) == [f[0] for f in FIELDS]
    dup = t.detection_id.duplicated(keep=False)
    if dup.any():
        sys.exit(f"{dup.sum()} records share an id:\n{t[dup].head()}")
    if t.isna().any().any():
        sys.exit(f"Missing values: {t.isna().sum()[lambda x: x > 0].to_dict()}")
    OUT.mkdir(parents=True, exist_ok=True)
    t.to_csv(OUT / "malakand_fire_detections.csv", index=False, encoding="utf8", lineterminator="\n")
    dd = pd.DataFrame(FIELDS, columns=["field", "type", "unit", "description"])
    dd.to_csv(OUT / "data_dictionary.csv", index=False, encoding="utf8", lineterminator="\n")
    s = t.groupby("sensor").agg(n=("date_utc", "size"), a=("date_utc", "min"), b=("date_utc", "max"))
    av = pd.read_csv(c.FIRMS / "data_availability.csv").set_index("data_id").max_date
    end = {("MODIS" if k == "MODIS" else "VIIRS " + k): av[v["api"] + "_SP"] for k, v in c.SENSORS.items()}
    table = "\n".join(f"| {k} | {r.n:,} | {r.a} | {r.b} | {end[k]} |" for k, r in s.iterrows())
    fields = "\n".join(f"| {a} | {u or '-'} | {m} |" for a, _, u, m in FIELDS)
    (OUT / "README.md").write_text(f"""# Satellite fire detections in Malakand Division, Pakistan, January 2001 to October 2026

Version {VERSION}, {time.strftime('%d %B %Y').lstrip('0')}. Author: {AUTHOR}, University of Swat.

One row is one fire pixel detected by MODIS or VIIRS (NASA FIRMS, standard processing) with its centre inside Malakand Division,
Khyber Pakhtunkhwa. District, tehsil, elevation and land cover were added to each record.

| Sensor | Records | First detection | Last detection | Standard data available to |
|---|---:|---|---|---|
{table}

Files: `malakand_fire_detections.csv` ({len(t):,} rows, UTF-8, comma separated), `data_dictionary.csv`, `README.md`.

## Processing

1. FIRMS standard-processing records were collected for a box around the Division: the FIRMS country archive for S-NPP and NOAA-20 to 2024, and the FIRMS area service for all MODIS and NOAA-21 records and for the others from 2025.
2. Exact duplicates (same satellite, time and position) were removed. Pixel centres were matched with the full-detail district and tehsil polygons.
3. Records of a FIRMS type other than 0 (presumed vegetation fire) were removed.
4. Near-real-time records were left out, because NASA replaces them later.
5. Confidence was put on one scale of low, nominal and high. No record was removed for low confidence; filter with `confidence_level`.
6. Elevation was read at the pixel centre. Land cover is the class with the largest share inside the pixel, using the pixel size given by FIRMS.

## Fields

| Field | Unit | Description |
|---|---|---|
{fields}

## Limits

- A record is a pixel with at least one fire. It is not a count of separate fires and not a burned area.
- Do not add sensors together: they often see the same fire.
- Fires can be missed because of cloud, smoke, dense canopy, terrain, small size or the time between overpasses.
- All MODIS records in this table are standard data of Collection 6.1, as confirmed by the FIRMS team (https://forum.earthdata.nasa.gov/viewtopic.php?t=8461). The field `firms_version` keeps the label of the source files: 6.03 up to December 2022 and 61.03 from January 2023. The two labels do not mean two collections.
- MODIS had mainly one satellite (Terra) before mid-2002. The VIIRS records start in 2012 (S-NPP), 2018 (NOAA-20) and 2023 (NOAA-21).
- Land cover is from 2021 and is applied to all years. It does not prove which vegetation burned.
- The present districts are applied to all years. Bar Swat (Upper Swat) consists of Matta, Bahrain and Khwazakhela tehsils, as notified in January 2026. Central Dir is not shown separately.

## Sources and licence

This table is released under CC BY 4.0. Please cite it and the sources:

- Mehmood, K. (2026). Satellite fire detections in Malakand Division, Pakistan, 2001 to 2026 (version {VERSION}) [Data set]. Zenodo. https://doi.org/{DOI}

- NASA FIRMS: MODIS standard product MCD14ML, Collection 6.1 (doi:10.5067/FIRMS/MODIS/MCD14ML) and VIIRS 375 m Collection 2 active fire products. We acknowledge the use of data from NASA's FIRMS (https://earthdata.nasa.gov/firms), part of NASA's Earth Science Data and Information System (ESDIS).
- OCHA COD-AB Pakistan v01 (CC BY-IGO), district and tehsil boundaries, modified.
- ESA WorldCover 2021 v200 (CC BY 4.0), doi:10.5281/zenodo.7254221. (c) ESA WorldCover project 2021, contains modified Copernicus Sentinel data (2021) processed by the ESA WorldCover consortium.
- Elevation: Copernicus DEM GLO-30, produced using Copernicus WorldDEM-30 (c) DLR e.V. 2010-2014 and (c) Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA; all rights reserved.
""", encoding="utf8", newline="\n")
    c.log(f"release table v{VERSION}: {len(t)} of {n_all} records", "release")
    print(s)


if __name__ == "__main__":
    main()
