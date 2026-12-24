import { useState } from 'react';
import type { Device, NetEvent } from '../model/network';
import { describeEvent, formatWhen } from './format';
import { ToneIcon } from './icons';

const PAGE = 12;

interface Props {
  events: NetEvent[];
  devices: Device[];
  at: number;
  onSelect: (id: string) => void;
}

export function EventLog({ events, devices, at, onSelect }: Props) {
  const [everything, setEverything] = useState(false);
  const [shown, setShown] = useState(PAGE);
  const byId = new Map(devices.map((d) => [d.id, d]));
  const relevant = everything ? events : events.filter((e) => e.kind !== 'left' && e.kind !== 'back');

  return (
    <section className="log" aria-labelledby="log-title">
      <div className="section-head">
        <h2 id="log-title">Cosa è successo</h2>
        <label className="switch">
          <input type="checkbox" checked={everything} onChange={(e) => setEverything(e.target.checked)} />
          <span>Anche chi va e viene</span>
        </label>
      </div>
      <ol>
        {relevant.slice(0, shown).map((event) => {
          const { text, tone } = describeEvent(event, byId.get(event.deviceId));
          return (
            <li key={event.id}>
              <button type="button" onClick={() => onSelect(event.deviceId)}>
                <ToneIcon tone={tone} />
                <span>{text}</span>
                <time dateTime={new Date(event.at).toISOString()}>{formatWhen(event.at, at)}</time>
              </button>
            </li>
          );
        })}
      </ol>
      {relevant.length === 0 && <p className="quiet">Ancora niente. Qui compaiono i guasti, i rallentamenti e i dispositivi nuovi.</p>}
      {relevant.length > shown && (
        <button type="button" className="plain" onClick={() => setShown(shown + PAGE)}>Mostra i precedenti</button>
      )}
    </section>
  );
}
