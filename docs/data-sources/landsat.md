# Landsat surface temperature (Milestone 4)

* Raw files: `data/raw/landsat/*.tif`, never modified. Each file is identified by SHA-256, so it is never ingested twice.
* Optional sidecar `<same name>.json`: satellite, acquisition_date, scene_cloud_cover, product_id, processing_note, source.
* Processed display image: `data/processed/landsat/obs_<id>.png`, reprojected to Web Mercator with nearest-neighbour resampling
  (no smoothing, no invented detail). Masked pixels are transparent.
* Colour scale is fixed at 24–48 °C so scenes are comparable.

## First file: KINFRA_Landsat_LST_20251031.tif (as ingested)
| Item | Value |
|---|---|
| CRS / size / pixel | EPSG:32643, 31 × 31, 100 m |
| Bounds | lat 8.5404–8.5683, lon 76.8442–76.8724 |
| Valid pixels | 209 of 961 |
| Min / max / mean / median / std | 28.4885 / 31.8587 / 29.1540 / 28.9636 / 0.6209 °C |
| Pixels touching the provisional campus | 69, of which 0 valid |
| Status | Not usable for the campus |

The valid pixels are over the sea; every land pixel was masked. The earlier export masked QA bit 7 (water) and other flags in a way that
removed all land. `scripts/earth_engine/landsat_kinfra_single_scenes.js` masks only QA bits 0–4, measures the clear fraction over the campus
and exports scenes that are at least 90 % clear.

## What the layer must never claim
Land-surface (skin) temperature of ground and roofs, at ~100 m. It is not air temperature, indoor temperature, real-time data or a
single-roof measurement. It never creates alerts.
