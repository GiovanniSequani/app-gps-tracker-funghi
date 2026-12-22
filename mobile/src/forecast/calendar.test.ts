import { describe, expect, it } from 'vitest';
import { buildIndexCalendar } from './calendar';

describe('single index calendar', () => {
  it('uses the latest published version, then extends it with forecast dates', () => {
    expect(buildIndexCalendar([
      { date: '2026_10_07', version: '1' }, { date: '2026_10_07', version: '10' },
      { date: '2026-10-06', version: '2' },
    ], ['2026-10-06', '2026-10-07', '2026-10-08', '2026-10-10'])).toEqual([
      { date: '2026-10-06', tileSet: { date: '2026-10-06', version: '2' } },
      { date: '2026-10-07', tileSet: { date: '2026_10_07', version: '10' } },
      { date: '2026-10-08', tileSet: null }, { date: '2026-10-10', tileSet: null },
    ]);
  });
  it('does not invent dates or reclassify gaps in the past as predictions', () => {
    expect(buildIndexCalendar([{ date: '2026-10-07', version: '1' }], ['2026-10-05', '2026-10-08']).map(day => day.date)).toEqual(['2026-10-07', '2026-10-08']);
    expect(buildIndexCalendar([])).toEqual([]);
  });
  it('keeps restricted published dates out of the forecast extension', () => {
    expect(buildIndexCalendar([{ date: '2026-09-30', version: '1' }], ['2026-10-07', '2026-10-08'], '2026-10-07').map(day => day.date)).toEqual(['2026-09-30', '2026-10-08']);
  });
});
