import type { IndexCalendarTile as TileSet } from '../map/indexCalendar';

export type IndexCalendarDate = { date: string; tileSet: TileSet | null };

export function latestIndexDate(tileSets: TileSet[], manifestIndexDate = ''): string {
  return tileSets.reduce((last, tile) => {
    const date = tile.date.replace(/_/g, '-');
    return date > last ? date : last;
  }, manifestIndexDate);
}

/** Published index dates take priority; forecasts only extend the latest index. */
export function buildIndexCalendar(tileSets: TileSet[], forecastDates: string[] = [], latestPublishedDate?: string): IndexCalendarDate[] {
  const dates = new Map<string, IndexCalendarDate>();
  for (const tileSet of tileSets) {
    const date = tileSet.date.replace(/_/g, '-');
    const previous = dates.get(date)?.tileSet;
    if (!previous || Number(tileSet.version) > Number(previous.version)) dates.set(date, { date, tileSet });
  }
  const boundary = latestPublishedDate?.replace(/_/g, '-') ?? [...dates.keys()].sort().at(-1);
  for (const date of forecastDates) {
    if ((!boundary || date > boundary) && !dates.has(date)) dates.set(date, { date, tileSet: null });
  }
  return [...dates.values()].sort((a, b) => a.date.localeCompare(b.date));
}
