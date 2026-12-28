"""Fire events of the Division, 2012 to 2025, from the global VIIRS fire-event dataset (Su, 2026, version of 5 August 2026)."""
import common as c

c.setup_gdal()
import geopandas as gpd
import pyarrow.compute as pc
import pyarrow.dataset as ds


def main():
    w, s, e, n = c.BOX
    f = pc.field
    cols = ["fire_id", "start_date", "end_date", "ign_lat", "ign_lon", "area_km2", "peak_der", "frp_mw", "duration_days",
            "active_days", "n_pixels", "quality_flag"]
    d = ds.dataset(c.source_paths()["fire_events"]).to_table(columns=cols, filter=(
        (f("ign_lon") >= w) & (f("ign_lon") <= e) & (f("ign_lat") >= s) & (f("ign_lat") <= n))).to_pandas()
    dist = gpd.read_file(c.RAW / "boundaries" / "malakand_tehsils.shp")
    g = gpd.GeoDataFrame(d, geometry=gpd.points_from_xy(d.ign_lon, d.ign_lat), crs=4326)
    g = g.sjoin(dist[["district", "tehsil", "geometry"]], predicate="within").drop(columns=["geometry", "index_right"])
    out = c.RAW / "fire_events"
    out.mkdir(parents=True, exist_ok=True)
    g.sort_values(["start_date", "fire_id"]).to_csv(out / "events.csv", index=False)
    c.log(f"{len(g)} fire events start inside the Division", "fire_events")


if __name__ == "__main__":
    main()
