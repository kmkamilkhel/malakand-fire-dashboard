"""Download FIRMS detections for the Division box, from the start dates in common.py to today (MODIS 2001, NOAA-21 2023, others 2025).

The key is read from config/firms_key.txt, which is excluded from Git. It is never printed or logged.
Standard-processing (SP) data are used where they exist and near-real-time (NRT) data after that.
Resumable: finished 5-day pieces are kept; pieces that can still change are downloaded again.
"""
import io
import json
import time
from concurrent.futures import ThreadPoolExecutor

import common as c
import pandas as pd
import requests
from tqdm import tqdm

API = "https://firms.modaps.eosdis.nasa.gov/api"
WORKERS = 4                   # parallel requests; a 5-day piece costs about 10 of the 5,000 transactions per 10 minutes
STATUS = "https://firms.modaps.eosdis.nasa.gov/mapserver/mapkey_status/"
DAYS = 5                      # the area API accepts 1 to 5 days
SETTLE = pd.Timedelta(days=5)  # recent NRT pieces may still grow


def read_key():
    key = c.KEY_FILE.read_text(encoding="utf-8-sig").strip() if c.KEY_FILE.exists() else ""
    if len(key) != 32 or not key.isalnum():
        raise SystemExit(f"Paste your 32-character FIRMS MAP_KEY into {c.KEY_FILE} and run again.")
    return key


def key_is_valid(key):
    """Above the limit FIRMS also answers "Invalid MAP_KEY"; its status page tells the two cases apart."""
    try:
        return "transaction_limit" in requests.get(f"{STATUS}?MAP_KEY={key}", timeout=60).text
    except requests.RequestException:
        return True


def get(path, key, tries=5):
    t = waits = 0
    while t < tries:
        try:
            r = requests.get(f"{API}/{path}".replace("{key}", key), timeout=120)
            if r.status_code == 200:
                return r.text
            if waits < 30 and ("transaction limit" in r.text or ("Invalid MAP_KEY" in r.text and key_is_valid(key))):
                if waits % 5 == 0:
                    c.log("FIRMS transaction limit reached, waiting for the 10-minute window", "fetch")
                waits += 1
                time.sleep(45)
                continue
            why = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            why = type(e).__name__       # the message itself would contain the key
        c.log(f"request failed ({why}), attempt {t + 1} of {tries}", "fetch")
        time.sleep(10 * (t + 1))
        t += 1
    raise RuntimeError("FIRMS did not answer after several attempts. Run the script again to continue.")


def main():
    key = read_key()
    c.CHUNKS.mkdir(parents=True, exist_ok=True)
    txt = get("data_availability/csv/{key}/ALL", key)
    if not txt.startswith("data_id"):
        raise SystemExit("FIRMS did not accept the key or changed its answer format.")
    av = pd.read_csv(io.StringIO(txt)).set_index("data_id")
    av.to_csv(c.FIRMS / "data_availability.csv")

    jobs = []
    for name, v in c.SENSORS.items():
        for kind in ("SP", "NRT"):
            src = f"{v['api']}_{kind}"
            if src not in av.index:
                c.log(f"{src} is not listed by FIRMS", "fetch")
                continue
            first, last = pd.Timestamp(av.at[src, "min_date"]), pd.Timestamp(av.at[src, "max_date"])
            start = pd.Timestamp(v["start"])
            if kind == "NRT" and f"{v['api']}_SP" in av.index:
                first = max(first, pd.Timestamp(av.at[f"{v['api']}_SP", "max_date"]) + pd.Timedelta(days=1))
            for d in pd.date_range(start, last, freq=f"{DAYS}D"):
                end = d + pd.Timedelta(days=DAYS - 1)
                if end < first:
                    continue
                jobs.append((src, d, end <= last - (SETTLE if kind == "NRT" else pd.Timedelta(0))))

    c.log(f"{len(jobs)} pieces of {DAYS} days", "fetch")
    box = ",".join(map(str, c.BOX))
    wanted = {f"{src}_{d:%Y%m%d}{'' if final else '_open'}.csv" for src, d, final in jobs}
    todo = [j for j in jobs if not (j[2] and (c.CHUNKS / f"{j[0]}_{j[1]:%Y%m%d}.csv").exists())]

    def piece(job):
        src, d, final = job
        f = c.CHUNKS / f"{src}_{d:%Y%m%d}{'' if final else '_open'}.csv"
        txt = get(f"area/csv/{{key}}/{src}/{box}/{DAYS}/{d:%Y-%m-%d}", key)
        if not txt.startswith("latitude"):
            raise RuntimeError(f"Unexpected answer for {src} {d:%Y-%m-%d}: " + txt[:100].replace(key, "[KEY]"))
        tmp = f.with_suffix(".tmp")
        tmp.write_text(txt, encoding="utf8")
        tmp.replace(f)

    with ThreadPoolExecutor(WORKERS) as pool:
        try:
            for _ in tqdm(pool.map(piece, todo), total=len(jobs), initial=len(jobs) - len(todo), desc="FIRMS pieces"):
                pass
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise
    new = len(todo)
    for f in c.CHUNKS.glob("*_open.csv"):   # superseded by a final piece
        if f.name not in wanted:
            f.unlink()
    (c.FIRMS / "fetch_complete.json").write_text(json.dumps(
        {"date": time.strftime("%Y-%m-%d"), "pieces": sorted(wanted)}), encoding="utf8")
    c.log(f"complete: {new} pieces downloaded, {len(jobs) - new} already present", "fetch")


if __name__ == "__main__":
    main()
