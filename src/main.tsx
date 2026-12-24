import '@fontsource/barlow/400.css';
import '@fontsource/barlow/500.css';
import '@fontsource/barlow/600.css';
import '@fontsource-variable/jetbrains-mono';
import './style.css';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { LiveSource } from './live/liveSource';

// Il sito online, creato con "--mode hub", chiede prima di accedere. Sul computer di casa si vede subito la propria rete.
const Gate = import.meta.env.MODE === 'hub' ? (await import('./ui/Gate')).Gate : null;

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {Gate ? <Gate /> : <App choices={[{ id: 'live', label: 'La mia rete', source: new LiveSource() }]} />}
  </StrictMode>,
);
