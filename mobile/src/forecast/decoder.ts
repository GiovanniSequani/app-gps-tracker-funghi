import { Unzlib } from 'fflate';
import { DataUnavailableError } from './errors';
import type { ForecastChunk, ForecastDay } from './types';

export function decompressForecastChunk(compressed: ArrayBuffer, rawLength: number): ArrayBuffer {
  if (!Number.isSafeInteger(rawLength) || rawLength < 4 || rawLength > 50 * 50 * 5 * 4) {
    throw new DataUnavailableError('Dimensione del chunk previsionale non valida.');
  }
  const raw = new Uint8Array(rawLength);
  let offset = 0;
  try {
    const decoder = new Unzlib(bytes => {
      if (offset + bytes.length > raw.length) throw new Error('size');
      raw.set(bytes, offset);
      offset += bytes.length;
    });
    const input = new Uint8Array(compressed);
    for (let i = 0; i < input.length; i += 256) decoder.push(input.subarray(i, i + 256), i + 256 >= input.length);
    if (offset !== rawLength) throw new Error('size');
  } catch {
    throw new DataUnavailableError('Chunk previsionale corrotto o di dimensione non valida.');
  }
  return raw.buffer;
}

export function decodeForecastCell(raw: ArrayBuffer, chunk: ForecastChunk, dates: string[], localRow: number, localCol: number): ForecastDay[] {
  const bytesPerCell = dates.length * 4;
  if (raw.byteLength !== chunk.rows * chunk.cols * bytesPerCell || !Number.isInteger(localRow) || !Number.isInteger(localCol)
    || localRow < 0 || localRow >= chunk.rows || localCol < 0 || localCol >= chunk.cols) {
    throw new DataUnavailableError('Cella previsionale fuori dai limiti del chunk.');
  }
  const offset = (localRow * chunk.cols + localCol) * bytesPerCell;
  const view = new DataView(raw);
  return dates.map((date, i) => {
    const value = view.getFloat32(offset + i * 4, true);
    if (!Number.isNaN(value) && (!Number.isFinite(value) || value < 0 || value > 100)) {
      throw new DataUnavailableError('Score previsionale non valido.');
    }
    return { date, score: Number.isNaN(value) ? null : value };
  });
}
