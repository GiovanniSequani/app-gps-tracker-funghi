# FunghiTracker

FunghiTracker maps daily environmental suitability for porcini and chanterelles
(finferli) in part of northeastern Italy. This repository contains the mobile
app and the backend that computes and publishes the index.

[Open the web map](https://web-funghi-index.pages.dev/mappa/) ·
[Web source code](https://github.com/GiovanniSequani/web-funghi-index)

- **Mobile** (`mobile/`): map layers, weather charts and point-by-point index
  analysis, plus GPS recording, mushroom waypoints and a private GPX archive.
  Built with Expo, React Native and MapLibre.
- **Backend** (`backend/`): Python pipelines for weather ingestion, terrain
  processing, scoring, forecasts and publication to Supabase.

## How the index works

The backend combines hourly DWD ICON-D2-RUC weather, HRS reanalysis when
available, and terrain and forest data. It scores each species on a 0–100
scale using a 19-day weather window and recent index history. If a day of
HRS and RUC data is missing, a verified forecast can fill the gap in the
scoring window while the original weather series stay separate.

Each daily index is a NetCDF on a 500 × 700 grid at 0.003° in EPSG:4326.
The pipeline publishes map tiles and datasets for point queries on Supabase.
A separate pipeline uses ICON-2I and ICON-EU to estimate the porcini index
from today through up to four days ahead.

The index describes environmental suitability. It cannot confirm that mushrooms
are present at a particular spot.

## Getting started

### Android preview

Install Node.js and the EAS CLI. Set `EXPO_PUBLIC_SUPABASE_URL` and
`EXPO_PUBLIC_SUPABASE_ANON_KEY` in the EAS `preview` environment.

```powershell
cd mobile
npm ci
eas build --platform android --profile preview
```

### Backend

Use Python 3.12. Run `uv sync --project backend --frozen` to install the Python
dependencies. Terrain preparation and tile generation also need GDAL and its
Python bindings (OSGeo4W on Windows).

The source rasters and weather series are stored outside Git. To prepare the
terrain, place the DEM at `backend/data/raw/dem/dsm_30m.tif` and the forest
mosaic at `backend/data/intermediate/forest/dlt_2023_mosaic.tif`. Run these
commands from the repository root in a GDAL-enabled Python environment:

```powershell
python -m backend.scripts.terrain.01_prepare_dem
python -m backend.scripts.terrain.02_prepare_forest
python -m backend.scripts.terrain.03_build_static_terrain_nc
```

With the terrain and [daily weather series](docs/weather-time-series.md) in
place, run `uv run --project backend python -m backend.scripts.index.run_index_pipeline`
to calculate the index locally.

To ingest weather and publish the daily index, configure `backend/.env` from
[`backend/.env.example`](backend/.env.example), check the OSGeo4W paths in the
[weather launcher](backend/scripts/meteo/run_auto_meteo_ruc.bat), then run
`.\backend\scripts\run_daily_fungus_pipeline.bat`.

[Technical documentation](docs/README.md) ·
[Published data](docs/public-data-contract.md) ·
[Forecast pipeline](docs/forecast-contract.md)
