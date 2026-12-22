import type { GridContract } from '../point-details/types';

export type ForecastPointer = {
  schema_version: 1;
  version: string;
  issued_at: string;
  valid_until: string;
  manifest_bucket: 'forecast-data';
  manifest_path: string;
  manifest_sha256: string;
};

export type ForecastChunk = { path: string; rows: number; cols: number; bytes: number; sha256: string };
export type ForecastQuality = { date: string; model: string; gust_partial?: boolean; quality_flags?: string[] };
export type ForecastManifest = GridContract & {
  schema_version: 1;
  version: string;
  issued_at: string;
  valid_until: string;
  official_index_date: string;
  dates: string[];
  species: string[];
  chunk_size: number;
  chunks: ForecastChunk[];
  compression: string;
  dtype: string;
  layout: string;
  nodata: string;
  units: string;
  crs: string;
  latitude_order: string;
  longitude_order: string;
  tile_scheme: string;
  tile_url_template: string;
  tile_zooms: [number, number];
  attribution: string[];
  models: Record<string, { run: string }>;
  quality: ForecastQuality[];
};
export type Forecast = { pointer: ForecastPointer; manifest: ForecastManifest };
export type ForecastDay = { date: string; score: number | null };
export type ForecastPoint = { version: string; row: number; col: number; days: ForecastDay[] };

export function isForecastFresh(forecast: Forecast, now = Date.now()): boolean {
  return Date.parse(forecast.pointer.valid_until) > now;
}

/** Unlike the legacy official-index fallback, forecast requires verified server access. */
export function canAccessForecast(authenticated: boolean, loading: boolean, access: { account_state: string; full_access: boolean } | null): boolean {
  return authenticated && !loading && access?.account_state === 'active' && access.full_access === true;
}
