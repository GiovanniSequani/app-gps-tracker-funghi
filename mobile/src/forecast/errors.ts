export class DataUnavailableError extends Error {}
export class OutsideCoverageError extends Error {}
export function throwIfAborted(signal?: AbortSignal): void {
  if (signal?.aborted) { const error = new Error('Richiesta annullata'); error.name = 'AbortError'; throw error; }
}
