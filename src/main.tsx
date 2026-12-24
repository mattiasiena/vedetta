import '@fontsource/barlow/400.css';
import '@fontsource/barlow/500.css';
import '@fontsource/barlow/600.css';
import '@fontsource-variable/jetbrains-mono';
import './style.css';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App, type Choice } from './App';

// Durante lo sviluppo si sceglie quale rete guardare. La demo pubblicata ha solo quella simulata e la dashboard
// del programma, creata con "--mode live", solo quella vera: l'altra sorgente resta fuori dai file.
const choices: Choice[] = [];
if (import.meta.env.MODE !== 'live') {
  choices.push({ id: 'sim', label: 'Rete simulata', source: new (await import('./sim/simulatedSource')).SimulatedSource() });
}
if (import.meta.env.MODE === 'live' || import.meta.env.DEV) {
  choices.push({ id: 'live', label: 'La mia rete', source: new (await import('./live/liveSource')).LiveSource() });
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App choices={choices} />
  </StrictMode>,
);
