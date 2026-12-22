# Weather time-series operations

## Daily publication recovery (2026-10-23)

The daily pipeline writes its pending commands atomically to
`backend/outputs/publication/daily_pipeline_state.json` before starting a batch.
An OS lock prevents concurrent daily runs. Successful commands are acknowledged
one at a time. On restart pending work runs **before meteo ingestion**, then the
normal pipeline considers newer dates. There are no added remote checks on
ordinary completed runs; keep this local state file across restarts.

- Index/features interrupted: rerun that index command. Completed earlier steps
  are not repeated. Tile generation/upload/manifest interrupted: rerun the tile
  command (rebuild and upload the known date; no reliance on a partial directory).
- Index-data, weather or history interrupted: rerun only that publisher with
  the original date. A partial chunk upload is safely repeated, not scanned.
  An already switched identical version is recognized by the publisher.
- Pointer switched but old-object deletion failed: index-data/history keep a
  `cleanup_pending.json` receipt in their local output root, outside the rebuilt
  version directory. Retry deletes only the recorded old paths and protects
  the current version. Weather promotion/old-version removal use the existing SQL.
- Tile cleanup interrupted: retry the corresponding cleanup command. Only after
  the old queue completes can a newer daily batch start, preserving recovery
  ordering and avoiding abandoned partial versions from that queue.
- Network failure, Ctrl+C or process termination leave the current command
  pending. A crash between remote success and local acknowledgement can repeat
  one command, which is intentionally idempotent. Skip flags conflicting with
  pending commands stop explicitly rather than discard that work.
- The first upgraded run reconciles the last pre-journal day using the exact
  tile manifest, public pointers and weather metadata once. In the October 22
  incident only history needs republication. A missing remote tile date triggers
  reconstruction of the latest local day. Older pre-journal orphan versions are
  not discovered by this one-time check. No recursive Storage listing is added.

HTTP 520..524 now receive the bounded retries already used for temporary errors.
Standalone `publish_index_history` writes its own log under `backend/logs/pipelines`.
After a failure, rerun the normal batch without `--force`; the saved queue keeps
the original interpreter, date and upload options. A standalone successful retry
is recognized when the daily subsequently retries the same pending publisher.
Deleting the journal loses stage-level progress and causes one-time reconciliation
again; a malformed journal stops safely instead of being silently discarded.

Validation: full backend suite 267 passed, then 22 focused recovery tests passed
including the additional end-to-end mocked daily restart into a newer day.
Coverage includes every stage interruption, crash before local acknowledgement,
skip conflicts, first-run reconciliation, 520..524 retries, and cleanup failure
after pointer promotion. No production uploads were performed for these tests.

## DWD availability checks (2026-10-20)

RUC raw files and D2 smi9 support are checked with a streamed GET of bytes
0..15. Live checks found HEAD timeouts for files that GET returned correctly
(RUC temperature and CLAT); the supposedly missing D2 smi9 file was also present.
Only HTTP 404/410 means unavailable. Transport errors, HTTP 429 and transient
server errors get up to three attempts; exhausted retries stop the pipeline
with `[METEO PROBE ERROR]` instead of silently reporting missing files and
`No unpublished complete day found`. Streams are closed even when Range is
ignored; `Connection: close` avoids retaining the connection. Complete-day
gates, required variables and scoring are unchanged.

Live verification on 2026-10-20: RUC run `2026101920`, leads 1..7 plus
precipitation baseline and CLAT/CLON, and its D2 smi9 support all available.
Check completed in 56.8 seconds, recovering two transient timeouts. Backend
suite: 245 passed; final focused meteo/gate checks: 28 passed. No scientific
datasets regenerated or published during this diagnosis.

After this fix rerun `backend/scripts/run_daily_fungus_pipeline.bat` normally;
no `--force` or deletion of local data is required.

## Forecast fallback (2026-10-07)

Scoring windows now use HRS > ICON-RUC > verified completed local forecast >
NaN for missing **dates**, including official index calculations. No forecast
is appended to the annual HRS/RUC series, and the daily publication gate is
unchanged. `weather_source=3` and JSON `forecast_fallback` record provenance;
features and official index metadata retain it. See `forecast-contract.md`
for retention, quality limitations and operations. Older descriptions below
of missing dates as NaN apply when no verified forecast fallback is available.

The daily downloader and complete-day publication gates are unchanged. After a
day reaches the existing aggregation/regridding gate, step 06 updates:

```text
backend/data/final/meteo/icon_ruc_time_series_YYYY.nc
backend/data/final/meteo/recovery_icon_ruc_time_series_YYYY.nc
```

The update is written to a temporary NetCDF one day at a time, validated, then
atomically promoted. Duplicate dates use the new complete daily input. The
recovery file is refreshed only from the validated active series. Legacy
`historic/meteo_recent_003deg_*.nc` files are used only for the first bootstrap;
no new snapshots are created.

## Index weather selection

For an index date the backend constructs exactly 19 calendar days ending on
that date. Each date uses:

1. the validated HRS day when all required variables and cells are valid;
2. otherwise the ICON-D2-RUC day;
3. otherwise nodata for that calendar date.

HRS gusts are verified as metres per second and converted to kilometres per
hour. `gust_mean` is not fabricated because the score only consumes
`gust_max`. The public 20-day weather dataset uses the same HRS/ICON composition.

## Importing HRS

Put the manually prepared NetCDF under `backend/data/` and run commands from
the repository root.

Validation only:

```powershell
python -m backend.scripts.meteo.validate_hrs --name backend/data/HRS_YYYYMMDD_YYYYMMDD.nc
```

Preview a complete run:

```powershell
python -m backend.scripts.meteo.run_hrs_reanalysis --name backend/data/HRS_YYYYMMDD_YYYYMMDD.nc --dry-run
```

Merge HRS without changing indices or Supabase:

```powershell
python -m backend.scripts.meteo.run_hrs_reanalysis --name backend/data/HRS_YYYYMMDD_YYYYMMDD.nc --merge-only
```

Merge and rebuild affected local indices without publication:

```powershell
python -m backend.scripts.meteo.run_hrs_reanalysis --name backend/data/HRS_YYYYMMDD_YYYYMMDD.nc --no-publish
```

Complete merge, chronological rebuild and publication:

```powershell
python -m backend.scripts.meteo.run_hrs_reanalysis --name backend/data/HRS_YYYYMMDD_YYYYMMDD.nc
```

To fill dates that do not yet have a local index or a retained remote tile set,
provide continuous, fully valid HRS coverage and an explicit end date:

```powershell
python -m backend.scripts.meteo.run_hrs_reanalysis --name backend/data/HRS_20260813_20260821.nc --backfill-through 2026-08-21
```

`--backfill-through` refuses incomplete HRS input: unlike an ordinary
reanalysis, it may not silently use ICON fallback inside the requested range.

The complete mode reads the exact `tiles/tile_sets.json` object. It republishes
affected retained dates and, only with `--backfill-through`, appends consecutive
dates newer than the current remote maximum. Publication is performed one date
at a time: upload a complete `_vN`, switch and verify that manifest entry, then
delete superseded versions before continuing. This bounds temporary Storage to
one extra tile set rather than an entire reanalysis interval.

Superseded discovery never lists the bucket root. It derives candidate prefixes
from deterministic local tile directories and probes each exact prefix with a
single-object query. A date with one remote version is untouched. When multiple
versions exist, the manifest version is kept. If retention already removed that
date from the manifest, the numerically newest version is kept (HRS revisions
increment the previous version). Other versions are deleted only from paths in
the matching local tile directory. Missing or inconsistent local inventories
stop cleanup without guessing. Preview or run the standalone recovery with:

```powershell
python -m backend.scripts.tiles.01_build_tiles_gdal --cleanup-superseded-only --dry-run --env-file backend/.env
python -m backend.scripts.tiles.01_build_tiles_gdal --cleanup-superseded-only --env-file backend/.env
```

If the latest retained date changes, `index-data` and public weather are rebuilt
only after all corresponding tile manifest switches succeed. Both daily and HRS
publication preflight the exact manifest object, so a quota restriction stops
before tile generation/upload without scanning Storage.

The script is deliberately rerunnable with the same HRS file. This supports
recovery after a failed index, tile or manifest publication.
