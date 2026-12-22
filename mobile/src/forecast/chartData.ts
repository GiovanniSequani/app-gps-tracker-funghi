import type { IndexHistoryPointData } from '../index-history/types';
import type { ForecastPoint } from './types';

export type IndexTimelineDay = { date: string; porciniScore: number | null; finferliScore: number | null; porciniForecast: number | null; predicted: boolean };

/** Official observations win on overlapping dates. Missing calendar days remain gaps. */
export function buildIndexTimeline(history: IndexHistoryPointData | null, forecast: ForecastPoint | null, currentPorcini?: { indexDate: string; porciniScore: number | null }): IndexTimelineDay[] {
  const official = [...(history?.days ?? [])];
  // The current official point can be newer than the history publication.
  // Anchor porcini to its genuine official value without extending finferli history.
  if (currentPorcini && currentPorcini.indexDate > (official.at(-1)?.date ?? '')) {
    official.push({ date: currentPorcini.indexDate, porciniScore: currentPorcini.porciniScore, finferliScore: null });
  }
  const boundary = official.at(-1)?.date;
  const predicted = (forecast?.days ?? []).filter(day => !boundary || day.date > boundary);
  const officialByDate = new Map(official.map(day => [day.date, day]));
  const forecastByDate = new Map(predicted.map(day => [day.date, day.score]));
  const first = official[0]?.date ?? predicted[0]?.date;
  const last = predicted.at(-1)?.date ?? boundary;
  if (!first || !last) return [];
  const days: IndexTimelineDay[] = [];
  for (let time = Date.parse(first + 'T00:00:00Z'); time <= Date.parse(last + 'T00:00:00Z'); time += 86_400_000) {
    const date = new Date(time).toISOString().slice(0, 10);
    const day = officialByDate.get(date);
    const adjacentPrediction = predicted[0] && Date.parse(predicted[0].date) - Date.parse(date) === 86_400_000;
    days.push({ date, porciniScore: day?.porciniScore ?? null, finferliScore: day?.finferliScore ?? null,
      porciniForecast: forecastByDate.get(date) ?? (date === boundary && adjacentPrediction ? day?.porciniScore ?? null : null),
      predicted: !boundary || date > boundary,
    });
  }
  return days;
}
