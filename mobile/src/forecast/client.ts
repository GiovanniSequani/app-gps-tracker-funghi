import { getAccountSupabaseClient, getAccountSupabaseConfig } from '../account/supabase';
import * as Crypto from 'expo-crypto';
import { strFromU8 } from 'fflate';
import { DataUnavailableError, OutsideCoverageError, throwIfAborted } from './errors';
import { coordinateToTerrainCell } from '../point-details/geo';
import type { PointCoordinate } from '../point-details/types';
import { decodeForecastCell, decompressForecastChunk } from './decoder';
import { isForecastFresh, type Forecast, type ForecastManifest, type ForecastPointer, type ForecastPoint } from './types';

let cachedManifest: { version: string; sha: string; value: ForecastManifest } | null = null;
const chunks = new Map<string, ArrayBuffer>();

function objectUrl(bucket: string, path: string): string {
  return `${getAccountSupabaseConfig().url}/storage/v1/object/public/${bucket}/${path}`;
}

async function readObject(url: string, maxBytes: number, signal?: AbortSignal): Promise<ArrayBuffer> {
  const response = await fetch(url, { signal, cache: 'force-cache' });
  if (!response.ok) throw new DataUnavailableError(`Dati previsionali non disponibili (${response.status}).`);
  if (Number(response.headers.get('content-length')) > maxBytes) throw new DataUnavailableError('Oggetto previsionale troppo grande.');
  // React Native fetch does not expose a ReadableStream. These public objects
  // are bounded by the manifest inventory; validate before and after reading.
  const result = await response.arrayBuffer();
  throwIfAborted(signal);
  if (result.byteLength > maxBytes) throw new DataUnavailableError('Oggetto previsionale troppo grande.');
  return result;
}

async function verifySha(bytes: ArrayBuffer, expected: string, signal?: AbortSignal): Promise<void> {
  // Expo Android requires Uint8Array, not ArrayBuffer.
  const digest = await Crypto.digest(Crypto.CryptoDigestAlgorithm.SHA256, new Uint8Array(bytes));
  throwIfAborted(signal);
  const hex = Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, '0')).join('');
  if (hex !== expected.toLowerCase()) throw new DataUnavailableError('Verifica SHA-256 della previsione fallita.');
}

export function validateForecastPointer(pointer: ForecastPointer, now = Date.now()): void {
  if (pointer.schema_version !== 1 || !/^\d{8}T\d{6}Z$/.test(pointer.version)
    || pointer.manifest_bucket !== 'forecast-data' || pointer.manifest_path !== `${pointer.version}/manifest.json`
    || !/^[a-f0-9]{64}$/i.test(pointer.manifest_sha256)
    || !Number.isFinite(Date.parse(pointer.issued_at)) || Date.parse(pointer.issued_at) > now
    || !Number.isFinite(Date.parse(pointer.valid_until)) || Date.parse(pointer.valid_until) <= now) {
    throw new DataUnavailableError('Previsione assente o scaduta.');
  }
}

export function validateForecastManifest(m: ForecastManifest, p: ForecastPointer): void {
  if (m.schema_version !== 1 || m.version !== p.version || m.issued_at !== p.issued_at || m.valid_until !== p.valid_until
    || m.rows !== 500 || m.cols !== 700 || m.step_deg !== .003 || m.chunk_size !== 50
    || !Number.isFinite(m.origin_lat) || !Number.isFinite(m.origin_lon)
    || !m.bbox || !Object.values(m.bbox).every(Number.isFinite) || m.bbox.west >= m.bbox.east || m.bbox.south >= m.bbox.north
    || m.crs !== 'EPSG:4326' || m.latitude_order !== 'ascending' || m.longitude_order !== 'ascending'
    || m.compression !== 'zlib' || m.dtype !== '<f4' || m.layout !== 'C-order [row,col,date]' || m.nodata !== 'NaN' || m.units !== 'score 0..100'
    || !Array.isArray(m.species) || m.species.length !== 1 || m.species[0] !== 'porcini'
    || !Array.isArray(m.dates) || m.dates.length < 1 || m.dates.length > 5
    || !m.dates.every((date, i) => /^\d{4}-\d{2}-\d{2}$/.test(date) && (i === 0 || m.dates[i - 1] < date))
    || m.tile_scheme !== 'xyz' || m.tile_url_template !== `forecast-tiles/${p.version}/{date}/porcini/{z}/{x}/{y}.png`
    || !Array.isArray(m.tile_zooms) || m.tile_zooms.length !== 2 || !m.tile_zooms.every(Number.isInteger)
    || m.tile_zooms[0] < 0 || m.tile_zooms[1] < m.tile_zooms[0] || m.tile_zooms[1] > 22
    || !Array.isArray(m.chunks) || m.chunks.length !== 140 || !Array.isArray(m.attribution) || !m.attribution.every(a => typeof a === 'string')
    || !Array.isArray(m.quality) || !m.quality.every(q => q && m.dates.includes(q.date) && typeof q.model === 'string' && (q.quality_flags === undefined || Array.isArray(q.quality_flags)))
    || !m.models || !Object.values(m.models).every(model => model && typeof model.run === 'string' && /^\d{10}$/.test(model.run))) {
    throw new DataUnavailableError('Manifest previsionale incompatibile.');
  }
  const paths = new Set<string>();
  for (const chunk of m.chunks) {
    const match = /^chunks\/r(\d{2})_c(\d{2})\.bin\.zlib$/.exec(chunk.path);
    if (!match || +match[1] >= 10 || +match[2] >= 14 || paths.has(chunk.path) || chunk.rows !== 50 || chunk.cols !== 50
      || !Number.isSafeInteger(chunk.bytes) || chunk.bytes <= 0 || chunk.bytes > 100_000 || !/^[a-f0-9]{64}$/i.test(chunk.sha256)) {
      throw new DataUnavailableError('Inventario chunk previsionale non valido.');
    }
    paths.add(chunk.path);
  }
}

export async function loadCurrentForecast(signal?: AbortSignal): Promise<Forecast> {
  throwIfAborted(signal);
  // No historical discovery or Storage pointer; the RPC is the only authority.
  const { data, error } = await getAccountSupabaseClient().rpc('current_forecast').abortSignal(signal ?? new AbortController().signal);
  throwIfAborted(signal);
  if (error) throw new Error('Impossibile verificare la previsione. Riprova.');
  if (!data) { clearForecastCaches(); throw new DataUnavailableError('Nessuna previsione valida disponibile.'); }
  const pointer = data as ForecastPointer;
  validateForecastPointer(pointer);
  let manifest: ForecastManifest;
  if (cachedManifest?.version === pointer.version && cachedManifest.sha === pointer.manifest_sha256) manifest = cachedManifest.value;
  else {
    clearForecastCaches();
    const raw = await readObject(objectUrl('forecast-data', pointer.manifest_path), 2 * 1024 * 1024, signal);
    await verifySha(raw, pointer.manifest_sha256, signal);
    manifest = JSON.parse(strFromU8(new Uint8Array(raw))) as ForecastManifest;
    validateForecastManifest(manifest, pointer);
    throwIfAborted(signal);
    cachedManifest = { version: pointer.version, sha: pointer.manifest_sha256, value: manifest };
  }
  validateForecastManifest(manifest, pointer);
  validateForecastPointer(pointer);
  return { pointer, manifest };
}

export function forecastTileUrl(forecast: Forecast, date: string): string {
  if (!isForecastFresh(forecast) || !forecast.manifest.dates.includes(date)) throw new DataUnavailableError('Data previsionale non disponibile.');
  return objectUrl('forecast-tiles', `${forecast.pointer.version}/${date}/porcini/{z}/{x}/{y}.png`);
}

export async function loadForecastPoint(point: PointCoordinate, forecast: Forecast, signal?: AbortSignal): Promise<ForecastPoint> {
  throwIfAborted(signal);
  if (!isForecastFresh(forecast)) throw new DataUnavailableError('Previsione scaduta.');
  const m = forecast.manifest;
  const cell = coordinateToTerrainCell(point, m, { rows: m.chunk_size, cols: m.chunk_size });
  if (!cell) throw new OutsideCoverageError('Punto fuori dalla griglia previsionale.');
  const chunk = m.chunks.find(c => c.path === `chunks/r${String(cell.chunkRow).padStart(2, '0')}_c${String(cell.chunkCol).padStart(2, '0')}.bin.zlib`);
  if (!chunk) throw new DataUnavailableError('Chunk previsionale non disponibile.');
  const key = `${m.version}/${chunk.path}`;
  let raw = chunks.get(key);
  if (!raw) {
    const compressed = await readObject(objectUrl('forecast-data', key), chunk.bytes, signal);
    if (compressed.byteLength !== chunk.bytes) throw new DataUnavailableError('Lunghezza del chunk previsionale non valida.');
    await verifySha(compressed, chunk.sha256, signal);
    raw = decompressForecastChunk(compressed, chunk.rows * chunk.cols * m.dates.length * 4);
    throwIfAborted(signal);
    if (cachedManifest?.version === m.version) {
      if (chunks.size >= 12) chunks.delete(chunks.keys().next().value!);
      chunks.set(key, raw);
    }
  }
  if (!isForecastFresh(forecast)) throw new DataUnavailableError('Previsione scaduta.');
  return { version: m.version, row: cell.row, col: cell.col, days: decodeForecastCell(raw, chunk, m.dates, cell.localRow, cell.localCol) };
}

export function clearForecastCaches(): void { cachedManifest = null; chunks.clear(); }
