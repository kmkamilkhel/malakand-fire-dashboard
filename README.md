# Malakand Fire Dashboard

Satellite fire detections (NASA FIRMS) in the ten districts of Malakand Division, Khyber Pakhtunkhwa, Pakistan.
**Online: https://kmkamilkhel.github.io/malakand-fire-dashboard/**

To use it on your computer, open `dashboard/index.html` in a browser. No server is needed; the terrain picture is included, and the OpenStreetMap background is offered only on the online page.

## Update the data

1. Create the environment once: `conda env create -f environment.yml --solver libmamba`
2. Copy `config/paths.example.json` to `config/paths.json`, enter the input locations and run `python scripts/01_collect_inputs.py` and `python scripts/02c_fire_events.py` once, in the environment `malakandfire`.
3. Put your FIRMS MAP_KEY in `config/firms_key.txt` (one line). Git ignores this file.
4. Run `update.bat`. It runs steps 02, 02b and 03 and opens the page. Step 02b needs a free NASA Earthdata login in the `.netrc` (or `_netrc`) file of your home folder.

The online page is updated when changed files in `dashboard/` are pushed to `main`.

Downloads can be stopped and started again; finished pieces are kept. FIRMS allows 5,000 transactions in 10 minutes, so the first full download takes about 45 minutes.

| Script | Purpose |
|---|---|
| `01_collect_inputs.py` | copies boundaries, elevation, land cover and archive files, cut to the Division |
| `02_fetch_firms.py` | downloads the fire detections from 2025 (MODIS from 2001, NOAA-21 from 2023) |
| `02b_burned_area.py` | adds new months to an existing archive of MODIS burned area |
| `02c_fire_events.py` | takes the Division out of the global fire-event dataset (once) |
| `03_build_data.py` | builds the detection table and the data files of the page |
| `04_release_table.py` | writes the cleaned, documented detection table to `release/` |
| `05a_fire_footprints.py`, `05b_burn_check.py`, `05c_burn_summary.py` | compare Sentinel-2 or Landsat images before and after each fire event and at places without fire; run `03_build_data.py` again to put the result on the page |
| `burn_severity.py` | burn severity report for one fire |
| `view_plots.py` | one local page with all plots (`view_plots.bat`) |

## Fire detection table for release

`python scripts/04_release_table.py` writes `release/malakand_fire_detections_v1.0/`: the table (CSV), a data dictionary and a README. It holds final (standard) NASA records only. Raise `VERSION` in the script before a new release.

## Burn severity report for one fire

    python scripts/burn_severity.py --boundary fire.shp --start 2025-06-08 --end 2025-06-13 --name "Batkhela fire"

Run it in the environment `malakandfire`. Give a fire boundary (Shapefile, GeoPackage, GeoJSON or KML) and the fire dates. The result is a two-page `report.pdf`, rasters of dNBR, RBR and severity class, and a table of areas, in `outputs/burn_severity/`.
Images are read from open STAC catalogues without an account: Sentinel-2 from 2017, Landsat before that (`--sensor landsat` to force it). `--window` sets the number of days searched before and after the fire (45).
`examples/` holds a test boundary, `batkhela_june_2025.geojson`, and its report, made with `--boundary examples/batkhela_june_2025.geojson` and the dates and name above. The boundary is drawn from MODIS burned pixels, not a surveyed line. The severity classes are not calibrated with field plots in Pakistan.

## Data

| Layer | Source | Licence |
|---|---|---|
| Fire detections | NASA FIRMS: MODIS standard product MCD14ML, Collection 6.1; VIIRS S-NPP, NOAA-20 and NOAA-21 375 m C2 | open, cite NASA FIRMS |
| Burned area | NASA MCD64A1 v061 (doi:10.5067/MODIS/MCD64A1.061) | open, cite NASA |
| Fire events | Su (2026), version of 5 August 2026, doi:10.5281/zenodo.21807914 | CC BY 4.0 |
| Districts and tehsils | OCHA COD-AB Pakistan v01, Swat divided into Swat and Bar Swat | CC BY-IGO |
| Land cover | ESA WorldCover 2021 v200 | CC BY 4.0 |
| Elevation and terrain | Copernicus DEM GLO-30 | free, with attribution |
| Burn severity images | Sentinel-2 L2A (Copernicus), Landsat Collection 2 (USGS) | open, with attribution |

The page and the table work without these steps. Steps 01 to 04 need the prepared input layers, which are not in this repository: district and tehsil polygons (fields `district`, `tehsil`, `area_km2`), a 100 m mean elevation grid and a land cover grid in an equal-area projection, the FIRMS country archive to 2024, the MCD64A1 archive and the global fire-event file (Su, 2026). The build stops if the S-NPP count for 2012 to 2024 differs from the checked value (5,263); change `REFERENCE_TOTAL` for another area.
`burn_severity.py` needs none of these and can be used for a fire in any region. All scripts were tested on Windows only.

## How to cite

Mehmood, K. (2026). Satellite fire detections in Malakand Division, Pakistan, 2001 to 2026 (version 1.0) [Data set]. Zenodo. https://doi.org/10.5281/zenodo.25720078

Please also cite NASA FIRMS and the other sources above.

## Licence

Code: MIT (`LICENSE`). Detection table, page data (`dashboard/data/`), text and figures: CC BY 4.0 (`LICENSE-data.md`). The sources above keep their own terms.

## Author

Kaleem Mehmood, University of Swat

The limits of the data are given on the "Notes and limits" page of the dashboard.
