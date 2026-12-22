# Indice documentazione

## Coordinamento

- `account-access-privacy-rollout.md`: backlog autorevole per account
  contributore, accesso pubblico/riservato all'indice, documenti legali,
  cancellazione, export, lifecycle temporaneo dei dataset modelling e rollout.
  Aggiornare stati e diario durante l'esecuzione dei task.
- [Termini](https://web-funghi-index.pages.dev/termini/),
  [Privacy](https://web-funghi-index.pages.dev/privacy/) e
  [Account e dati](https://web-funghi-index.pages.dev/account-e-dati/).

## Contratti e regole

- `contributor-account-contract.md`: schema target minimo e stati dell'account
  contributore.
- `auth-email-setup.md`: configurazione, audit e collaudo di Gmail SMTP,
  conferma email, recovery e callback web/mobile.
- `account-lifecycle-runbook.md`: rollout e recovery degli stati account e del
  dispatcher lifecycle.
- `account-lifecycle-frontend-handoff.md`: contratto lifecycle per i client.
- `account-rights-runbook.md`: export, cancellazione riprendibile e retention
  delle email di servizio.
- `account-rights-frontend-handoff.md`: RPC e flussi export/cancellazione per
  web e mobile.
- `dependency-security-runbook.md`: lock Python, dependency gate, SBOM,
  eccezioni advisory e verifica sicura della chiave Google storica.
- `user-accounts-gpx-contract.md`: contratto tecnico corrente di account e GPX.
- `public-data-contract.md`: contratti dei dataset pubblici.
- `weather-time-series.md`: serie temporali meteo.
- `forecast-contract.md`: pipeline porcini previsionale, fallback anche per
  scoring ufficiale, contratto pubblico e gate della prima pubblicazione.
- `map-camera-rules.md`: invarianti della camera della mappa.
- `modelling-context.md`: contesto tecnico e vincoli di lifecycle per la chat
  modelling; effort, target e split restano scelte metodologiche.
- `modelling-notes.md`: decisioni, risultati e problemi metodologici del
  modelling.

Il piano di rollout descrive il target futuro. I contratti tecnici descrivono
il comportamento corrente finché i relativi task non sono completati. Non
confondere i due stati durante l'implementazione.
