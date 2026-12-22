import React from 'react';
import MapLibreGL from '@maplibre/maplibre-react-native';
import { forecastTileUrl } from './client';
import { isForecastFresh, type Forecast } from './types';

export function ForecastLayer({ forecast, date, opacity }: { forecast: Forecast; date: string; opacity: number }) {
  if (!isForecastFresh(forecast) || !forecast.manifest.dates.includes(date)) return null;
  return <MapLibreGL.RasterSource id="forecast-source" key={`${forecast.pointer.version}/${date}`}
    tileUrlTemplates={[forecastTileUrl(forecast, date)]} tileSize={256}
    minZoomLevel={forecast.manifest.tile_zooms[0]} maxZoomLevel={forecast.manifest.tile_zooms[1]}
    attribution={forecast.manifest.attribution.join(' · ')}>
    <MapLibreGL.RasterLayer id="forecast-layer" belowLayerID="esri-places-layer" style={{ rasterOpacity: opacity }} />
  </MapLibreGL.RasterSource>;
}
