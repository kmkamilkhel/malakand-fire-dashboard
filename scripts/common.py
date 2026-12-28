"""Shared settings for the Malakand fire dashboard."""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
FIRMS = RAW / "firms"
CHUNKS = FIRMS / "chunks"
PROCESSED = ROOT / "data" / "processed"
WEB = ROOT / "dashboard"
LOGS = ROOT / "logs"
KEY_FILE = ROOT / "config" / "firms_key.txt"

# west, south, east, north: Division extent plus a small margin
BOX = (71.10, 34.08, 73.94, 36.98)
API_START = "2025-01-01"          # archive files are used before this date

# code, FIRMS source prefix, archive folder, first day requested from the API
SENSORS = {
    "S-NPP": dict(api="VIIRS_SNPP", folder="viirs-snpp", start=API_START),
    "NOAA-20": dict(api="VIIRS_NOAA20", folder="viirs-jpss1", start=API_START),
    "NOAA-21": dict(api="VIIRS_NOAA21", folder=None, start="2023-02-25"),
    "MODIS": dict(api="MODIS", folder="modis", start="2001-01-02"),
}


def setup_gdal():
    share = Path(sys.prefix) / "Library" / "share"
    os.environ.setdefault("GDAL_DATA", str(share / "gdal"))
    os.environ.setdefault("GDAL_DRIVER_PATH", str(share.parent / "lib" / "gdalplugins"))
    os.environ.setdefault("PROJ_DATA", str(share / "proj"))


def log(msg, name):
    LOGS.mkdir(exist_ok=True)
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(LOGS / f"{name}.log", "a", encoding="utf8") as f:
        f.write(line + "\n")


def source_paths():
    return {k: Path(v) for k, v in json.loads((ROOT / "config" / "paths.json").read_text(encoding="utf8")).items()}
