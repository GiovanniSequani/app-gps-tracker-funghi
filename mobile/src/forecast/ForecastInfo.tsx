import React from 'react';
import { Alert, Linking, StyleSheet, Text, TouchableOpacity } from 'react-native';
import type { Forecast } from './types';

/** Emission and attribution are consultable without permanently expanding either screen. */
export function ForecastInfo({ forecast }: { forecast: Forecast }) {
  const issued = new Date(forecast.pointer.issued_at).toLocaleString('it-IT', {
    day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Rome',
  });
  const openSource = (url: string) => { void Linking.openURL(url).catch(() => Alert.alert('Impossibile aprire la fonte')); };
  return <TouchableOpacity accessibilityRole="button" accessibilityLabel={`Emissione ${issued}. Mostra fonti della previsione`}
    style={styles.button} onPress={() => Alert.alert('Previsione porcini',
      `Emissione ${issued} (ora italiana).\n\n${forecast.manifest.attribution.join('\n\n')}\n\nElaborazione FunghiTracker.`, [
        { text: 'Chiudi', style: 'cancel' },
        { text: 'ItaliaMeteo', onPress: () => openSource('https://dati.agenziaitaliameteo.it/dataset/previsioni-meteorologiche-modello-icon-2i') },
        { text: 'DWD', onPress: () => openSource('https://opendata.dwd.de/weather/nwp/icon-eu/grib/') },
      ])}>
    <Text style={styles.text}>Emissione {issued} ⓘ</Text>
  </TouchableOpacity>;
}
const styles = StyleSheet.create({
  button: { minHeight: 44, justifyContent: 'center' },
  text: { color: '#9aab9c', fontSize: 12, lineHeight: 18 },
});
