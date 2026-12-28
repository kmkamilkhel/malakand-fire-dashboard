"""Summary of the burn check: how many fires show a burn in the satellite images, and how many do not.

The limit is set from the places without fire, not from the fires: the share of the ground with dNBR of 0.10 or more that only
5 % of those places reach, for each sensor and season. A fire shows a burn when its share is above that limit and above all of its
own comparison places. "No burn seen" is not a false detection: small fires and surface fires under trees can stay invisible.

    python scripts/05c_burn_summary.py
"""
import json

import common as c
import geopandas as gpd
import numpy as np
import pandas as pd

OUT = c.ROOT / "outputs" / "burn_check"
CLEAR = .5                       # smallest share of clear ground for a result
COVER = {10: "Tree cover", 20: "Shrubland", 30: "Grassland", 40: "Cropland", 60: "Bare or sparse"}


def load(name):
    rows, places = [], []
    for p in sorted((OUT / name).glob("*.json")):
        r = json.loads(p.read_text())
        f, past = r.get("fire", {}), r.get("past", {})
        month = int(META.loc[r["fire_id"], "start_date"][5:7])
        key = dict(fire_id=r["fire_id"], sensor=r["sensor"].split()[0], season="November to April" if month in (11, 12, 1, 2, 3, 4) else "May to October")
        good = [k for k in r["controls"] if k.get("clear", 0) >= CLEAR and "share10" in k]
        places += [key | k for k in good]
        rows.append(key | dict(cover=COVER.get(r["main_cover"], "Other"), clear=f.get("clear", 0), share10=f.get("share10"), share27=f.get("share27"), median=f.get("median"),
                               p90=f.get("p90"), patch_ha=f.get("patch_ha"), n_controls=len(good), control_max=max([k["share10"] for k in good], default=np.nan),
                               past_share10=past.get("share10") if past.get("clear", 0) >= CLEAR else None, days_after=r.get("days_after"), reason=r.get("none", "")))
    return pd.DataFrame(rows), pd.DataFrame(places)


def judge(t, limits):
    t["limit"] = [limits.get((s, q), np.nan) for s, q in zip(t.sensor, t.season)]
    seen = (t.share10 > t.limit) & ~(t.share10 <= t.control_max)
    t["result"] = np.where(t.share10.isna() | (t.clear < CLEAR), "No clear image", np.where(seen, "Burn seen", "No burn seen"))
    return t


def table(t, by, order=None):
    x = pd.crosstab(t[by], t.result).reindex(columns=["Burn seen", "No burn seen", "No clear image"], fill_value=0)
    x = x.reindex(order) if order else x
    x["Fires"] = x.sum(axis=1)
    x["Seen, % of clear"] = (100 * x["Burn seen"] / (x["Burn seen"] + x["No burn seen"])).round(0)
    print(f"\n{x.to_string()}")


fires = gpd.read_file(OUT / "footprints.gpkg")
visits = gpd.read_file(OUT / "visits.gpkg")
META = pd.concat([fires[["fire_id", "start_date"]], visits[["fire_id", "start_date"]]]).set_index("fire_id")
t, places = load("fires")
limits = places.groupby(["sensor", "season"]).share10.quantile(.95).to_dict()
print("Comparison places:", len(places), "\nLimits (share of ground with dNBR >= 0.10):")
print(places.groupby(["sensor", "season"]).share10.describe(percentiles=[.5, .95]).round(3).to_string())
t = judge(t, limits).merge(fires[["fire_id", "start_date", "end_date", "district", "tehsil", "ign_lat", "ign_lon", "area_km2", "frp_mw", "n_pixels", "group", "mcd64a1"]], on="fire_id")
t["year"] = t.start_date.str[:4]
t["size"] = pd.cut(t.area_km2, [0, .5, 1, 2, 999], labels=["< 0.5 km2", "0.5 to 1", "1 to 2", "> 2"], right=False)
print(f"\nFires: {len(t)}\n{t.result.value_counts().to_string()}")
for by in ("size", "sensor", "season", "cover", "district", "year", "mcd64a1"):
    table(t, by)

# how often the same rule finds a 'burn' where there was no fire
past = t[t.past_share10.notna()]
print(f"\nSame ground one year earlier above the limit: {(past.past_share10 > past.limit).sum()} of {len(past)}")
q = places.copy()
q["limit"] = [limits[k] for k in zip(q.sensor, q.season)]
q["rank_max"] = q.groupby("fire_id").share10.transform("max")
print(f"Comparison places above the limit and highest of their group: {((q.share10 > q.limit) & (q.share10 == q.rank_max)).sum()} of {len(q)}")
print("Limit moved to the 90th and 99th percentile:", {p: int(((t.share10 > [places.groupby(['sensor', 'season']).share10.quantile(p)[k] for k in zip(t.sensor, t.season)]) & ~(t.share10 <= t.control_max) & (t.clear >= CLEAR)).sum()) for p in (.9, .99)})
t.drop(columns="season").to_csv(OUT / "burn_check_fires.csv", index=False)

if (OUT / "visits").exists():
    v, _ = load("visits")
    v = judge(v, limits).merge(visits.drop(columns="geometry"), on="fire_id").rename(columns={"fire_id": "SITE_ID"})
    print("\nSite visit places")
    print(pd.crosstab(v.SITE_TYPE, v.result).to_string())
    v.to_csv(OUT / "burn_check_visit_sites.csv", index=False)
