# Satellite fire detections in Malakand Division, Pakistan, January 2001 to October 2026

Version 1.0, 28 December 2026. Author: Kaleem Mehmood, University of Swat.

One row is one fire pixel detected by MODIS or VIIRS (NASA FIRMS, standard processing) with its centre inside Malakand Division,
Khyber Pakhtunkhwa. District, tehsil, elevation and land cover were added to each record.

| Sensor | Records | First detection | Last detection | Standard data available to |
|---|---:|---|---|---|
| MODIS | 1,424 | 2001-01-15 | 2026-10-20 | 2026-10-31 |
| VIIRS NOAA-20 | 4,855 | 2018-04-28 | 2026-07-15 | 2026-09-30 |
| VIIRS NOAA-21 | 2,618 | 2023-03-06 | 2026-09-12 | 2026-09-30 |
| VIIRS S-NPP | 7,223 | 2012-01-31 | 2026-09-25 | 2026-09-30 |

Files: `malakand_fire_detections.csv` (16,120 rows, UTF-8, comma separated), `data_dictionary.csv`, `README.md`.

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
| detection_id | - | Unique record name: sensor, date, time, latitude, longitude |
| sensor | - | MODIS, VIIRS S-NPP, VIIRS NOAA-20 or VIIRS NOAA-21 |
| satellite | - | Satellite code or name as given by FIRMS |
| date_utc | YYYY-MM-DD | Acquisition date, UTC |
| time_utc | HH:MM | Acquisition time, UTC |
| datetime_pkt | YYYY-MM-DD HH:MM | Acquisition date and time in Pakistan Standard Time (UTC + 5 hours; daylight saving of 2002, 2008 and 2009 not applied) |
| latitude | degrees, WGS 84 | Latitude of the pixel centre |
| longitude | degrees, WGS 84 | Longitude of the pixel centre |
| scan_km | km | Pixel size across the track |
| track_km | km | Pixel size along the track |
| day_night | - | D day, N night, as given by FIRMS |
| frp_mw | MW | Fire radiative power of the pixel |
| confidence_firms | - | Original FIRMS value: percent for MODIS; l, n or h for VIIRS |
| confidence_level | - | low, nominal or high. MODIS: below 30 low, 30 to 79 nominal, 80 and above high |
| firms_type | - | FIRMS hot spot type; 0 = presumed vegetation fire. Other types were removed |
| firms_version | - | Version label as given by FIRMS; all MODIS records are Collection 6.1 whatever the label |
| district | - | District that holds the pixel centre |
| tehsil | - | Tehsil that holds the pixel centre |
| elevation_m | m | Copernicus DEM GLO-30, 100 m mean, at the pixel centre |
| land_cover | - | ESA WorldCover 2021 class that covers most of the pixel (scan by track) |
| land_cover_share_pct | percent | Share of the pixel covered by that class |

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

- Mehmood, K. (2026). Satellite fire detections in Malakand Division, Pakistan, 2001 to 2026 (version 1.0) [Data set]. Zenodo. https://doi.org/10.5281/zenodo.25720078

- NASA FIRMS: MODIS standard product MCD14ML, Collection 6.1 (doi:10.5067/FIRMS/MODIS/MCD14ML) and VIIRS 375 m Collection 2 active fire products. We acknowledge the use of data from NASA's FIRMS (https://earthdata.nasa.gov/firms), part of NASA's Earth Science Data and Information System (ESDIS).
- OCHA COD-AB Pakistan v01 (CC BY-IGO), district and tehsil boundaries, modified.
- ESA WorldCover 2021 v200 (CC BY 4.0), doi:10.5281/zenodo.7254221. (c) ESA WorldCover project 2021, contains modified Copernicus Sentinel data (2021) processed by the ESA WorldCover consortium.
- Elevation: Copernicus DEM GLO-30, produced using Copernicus WorldDEM-30 (c) DLR e.V. 2010-2014 and (c) Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA; all rights reserved.
