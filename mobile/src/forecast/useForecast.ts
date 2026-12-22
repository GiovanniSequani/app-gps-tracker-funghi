import { useCallback, useEffect, useState } from 'react';
import type { PointCoordinate } from '../point-details/types';
import { clearForecastCaches, loadCurrentForecast, loadForecastPoint } from './client';
import { DataUnavailableError, OutsideCoverageError } from './errors';
import { isForecastFresh, type Forecast, type ForecastPoint } from './types';

export type ForecastStatus = 'idle' | 'loading' | 'ready' | 'unavailable' | 'error';
export type ForecastControl = { forecast: Forecast | null; status: ForecastStatus; retry: () => void };

/** Cache-only account access deliberately cannot enable this hook. No account refresh here. */
export function useForecast(owner: string | null, active: boolean, online: boolean | null): ForecastControl {
  const [result, setResult] = useState<{ owner: string; forecast: Forecast | null; status: ForecastStatus } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt(n => n + 1), []);
  useEffect(() => {
    if (!owner) { clearForecastCaches(); setResult(null); return; }
    if (!active) return;
    if (online === false) { setResult({ owner, forecast: null, status: 'unavailable' }); return; }
    let cancelled = false;
    let controller: AbortController | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const refresh = async () => {
      controller = new AbortController();
      const timeout = setTimeout(() => controller?.abort(), 15_000);
      setResult(old => old?.owner === owner && old.forecast && isForecastFresh(old.forecast)
        ? old : { owner, forecast: null, status: 'loading' });
      try {
        const forecast = await loadCurrentForecast(controller.signal);
        if (!cancelled) setResult(old => ({ owner, status: 'ready', forecast:
          old?.owner === owner && old.forecast?.pointer.version === forecast.pointer.version &&
          old.forecast.pointer.manifest_sha256 === forecast.pointer.manifest_sha256 &&
          old.forecast.pointer.valid_until === forecast.pointer.valid_until ? old.forecast : forecast }));
      } catch (error) {
        if (!cancelled) { clearForecastCaches(); setResult({ owner, forecast: null, status: error instanceof DataUnavailableError ? 'unavailable' : 'error' }); }
      } finally {
        clearTimeout(timeout);
        if (!cancelled) timer = setTimeout(refresh, 60_000);
      }
    };
    void refresh();
    return () => { cancelled = true; controller?.abort(); clearTimeout(timer); };
  }, [owner, active, online, attempt]);
  const forecast = owner && result?.owner === owner && result.forecast && isForecastFresh(result.forecast) ? result.forecast : null;
  useEffect(() => {
    if (!forecast) return;
    const timer = setTimeout(() => {
      clearForecastCaches(); setResult(null); retry();
    }, Math.min(2_147_483_647, Math.max(0, Date.parse(forecast.pointer.valid_until) - Date.now())));
    return () => clearTimeout(timer);
  }, [forecast, retry]);
  return { forecast: online === false ? null : forecast, status: !owner ? 'idle' : online === false ? 'unavailable'
    : result?.owner === owner ? result.status === 'ready' && !forecast ? 'unavailable' : result.status : 'loading', retry };
}

export function useForecastPoint(point: PointCoordinate, forecast: Forecast | null) {
  const key = forecast ? `${forecast.pointer.version}/${point.latitude}/${point.longitude}` : '';
  const [result, setResult] = useState<{ key: string; data: ForecastPoint | null; message: string | null } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt(n => n + 1), []);
  useEffect(() => {
    if (!forecast) { setResult(null); return; }
    let cancelled = false;
    const controller = new AbortController();
    setResult(null);
    const timeout = setTimeout(() => controller.abort(), 15_000);
    void loadForecastPoint(point, forecast, controller.signal).then(data => {
      if (!cancelled) setResult({ key, data, message: null });
    }).catch(error => {
      if (!cancelled) setResult({ key, data: null, message: error instanceof OutsideCoverageError
        ? 'Previsione fuori copertura.' : 'Previsione non disponibile per questo punto.' });
    }).finally(() => clearTimeout(timeout));
    return () => { cancelled = true; controller.abort(); clearTimeout(timeout); };
  }, [key, forecast, attempt]);
  const visible = forecast && isForecastFresh(forecast) && result?.key === key ? result : null;
  return { data: visible?.data ?? null, message: visible?.message ?? null, loading: !!forecast && !visible, retry };
}
