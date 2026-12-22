import fs from 'node:fs';
import { URL } from 'node:url';
import { describe, expect, it } from 'vitest';
const read = (name: string) => fs.readFileSync(new URL(name, import.meta.url), 'utf8');

describe('mobile forecast integration boundaries', () => {
  it('requires server access, excluding cache-only, errors and offline sessions', () => {
    const app = read('../../App.tsx');
    const gate = app.slice(app.indexOf('const forecastAllowed'), app.indexOf('const canQueueRecordingLocally'));
    for (const value of ['canAccessForecast', '!indexAccessReady', 'accountLifecycle.error', 'accountLifecycle.usingCachedAccess', 'accountSession.offline', 'accountLifecycle.access']) expect(gate).toContain(value);
  });
  it('only changes raster sources, never camera, recording or map identity', () => {
    const layer = read('./ForecastLayer.tsx');
    expect(layer).toContain('maxZoomLevel={forecast.manifest.tile_zooms[1]}');
    expect(layer).toContain('belowLayerID="esri-places-layer"');
    for (const file of ['./ForecastLayer.tsx', './useForecast.ts', '../map/IndexDateCalendarModal.tsx', '../index-data/IndexAnalysisScreen.tsx']) {
      expect(read(file)).not.toMatch(/runCameraCommand|setCamera|fitBounds|startRecording|stopRecording|<MapView/);
    }
    const app = read('../../App.tsx');
    expect(app).toContain('!props.forecastDate && !tilesLoading');
    expect(app).toContain('props.forecastDate > props.latestIndexDate');
    expect(app).not.toMatch(/key=\{[^}]*forecast/);
  });
  it('keeps current diagnostics separately dated and never adds finferli predictions', () => {
    expect(read('../index-data/IndexAnalysisScreen.tsx')).toContain('Analisi del {formatItalianDate(state.data.indexDate)}');
    const chart = read('../index-history/IndexHistoryChart.tsx');
    expect(chart).toContain('strokeDashArray3: [5, 4]');
    expect(chart).not.toContain('data4:');
    expect(chart).toContain('color3: COLORS.porcini');
    expect(chart).toContain('hideDataPoint: !day.predicted || day.porciniForecast === null');
  });
});
