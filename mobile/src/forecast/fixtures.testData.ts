import type { Forecast, ForecastManifest, ForecastPointer } from './types';

export function forecastFixture(): Forecast {
  const pointer: ForecastPointer = {
    schema_version: 1, version: '20261007T152901Z', issued_at: '2026-10-07T15:29:01+00:00', valid_until: '2026-10-11T22:00:00+00:00',
    manifest_bucket: 'forecast-data', manifest_path: '20261007T152901Z/manifest.json', manifest_sha256: 'a'.repeat(64),
  };
  const manifest: ForecastManifest = {
    ...pointer, rows: 500, cols: 700, step_deg: .003, chunk_size: 50, crs: 'EPSG:4326',
    bbox: { south: 45.6, north: 47.1, west: 10.4, east: 12.5 }, origin_lat: 45.60150146484375, origin_lon: 10.40149974822998,
    dates: ['2026-10-07', '2026-10-08', '2026-10-09', '2026-10-10', '2026-10-11'], species: ['porcini'],
    compression: 'zlib', dtype: '<f4', layout: 'C-order [row,col,date]', nodata: 'NaN', units: 'score 0..100',
    latitude_order: 'ascending', longitude_order: 'ascending', official_index_date: '2026-10-06',
    tile_scheme: 'xyz', tile_url_template: `forecast-tiles/${pointer.version}/{date}/porcini/{z}/{x}/{y}.png`, tile_zooms: [3, 11],
    attribution: ['Fonte: Agenzia nazionale per la meteorologia e climatologia ItaliaMeteo / Arpae; CC BY 4.0', 'ICON-EU: Deutscher Wetterdienst (DWD), dati modificati da FunghiTracker'],
    models: { icon2i: { run: '2026100712' }, iconeu: { run: '2026100700' } },
    quality: [{ date: '2026-10-11', model: 'iconeu', gust_partial: true }],
    chunks: Array.from({ length: 140 }, (_, i) => ({ rows: 50, cols: 50, path: `chunks/r${String(Math.floor(i / 14)).padStart(2, '0')}_c${String(i % 14).padStart(2, '0')}.bin.zlib`, bytes: 1000, sha256: 'b'.repeat(64) })),
  };
  return { pointer, manifest };
}
