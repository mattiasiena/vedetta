import { useState } from 'react';
import { displayName, isUp, type Device } from '../model/network';
import { describeStatus, describeVendor, formatMs } from './format';
import { ToneIcon } from './icons';

const FILTERS = {
  all: { label: 'Tutti', keep: () => true },
  problems: { label: 'Con problemi', keep: (d: Device) => d.status === 'degraded' || d.status === 'unreachable' || (d.status === 'offline' && d.watched) },
  strangers: { label: 'Da riconoscere', keep: (d: Device) => !d.known },
  away: { label: 'Non in rete', keep: (d: Device) => !isUp(d.status) },
};
type Filter = keyof typeof FILTERS;

const ipOrder = (ip: string) => ip.split('.').reduce((n, part) => n * 256 + Number(part), 0);

interface Props {
  devices: Device[];
  selectedId: string;
  onSelect: (id: string) => void;
  searching: boolean;
  /** Assente quando non si può cercare, per esempio se il programma è fermo. */
  onSearch: (() => void) | undefined;
}

export function DeviceTable({ devices, selectedId, onSelect, searching, onSearch }: Props) {
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<Filter>('all');

  const wanted = query.trim().toLowerCase();
  const rows = devices
    .filter((d) => d.kind !== 'internet' && FILTERS[filter].keep(d))
    .filter((d) => [displayName(d), d.hostname, d.tag, d.ip, d.mac, d.vendor].some((v) => v?.toLowerCase().includes(wanted)))
    .sort((a, b) => ipOrder(a.ip) - ipOrder(b.ip));

  return (
    <section className="devices" aria-labelledby="devices-title">
      <div className="section-head">
        <h2 id="devices-title">Dispositivi</h2>
        <button type="button" className="plain" disabled={searching || !onSearch} onClick={onSearch}>{searching ? 'Cerco…' : 'Cerca nuovi'}</button>
        <input
          id="device-search" type="search" value={query} onChange={(e) => setQuery(e.target.value)}
          placeholder="Nome, gruppo, IP, MAC…" aria-label="Cerca un dispositivo"
        />
        <div className="segmented" role="group" aria-label="Quali dispositivi mostrare">
          {(Object.keys(FILTERS) as Filter[]).map((f) => (
            <button key={f} type="button" aria-pressed={f === filter} onClick={() => setFilter(f)}>{FILTERS[f].label}</button>
          ))}
        </div>
      </div>
      <table>
        <thead>
          <tr>
            <th scope="col">Nome</th>
            <th scope="col">Stato</th>
            <th scope="col" className="extra">Gruppo</th>
            <th scope="col">IP</th>
            <th scope="col" className="extra mac">MAC</th>
            <th scope="col" className="extra">Produttore</th>
            <th scope="col" className="number">Latenza</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((d) => {
            const { text, tone } = describeStatus(d);
            return (
              <tr key={d.id} className={d.id === selectedId ? 'selected' : undefined}>
                <th scope="row"><button type="button" onClick={() => onSelect(d.id)}>{displayName(d)}</button></th>
                <td><span className="with-icon"><ToneIcon tone={tone} />{text}</span></td>
                <td className="extra">{d.tag}</td>
                <td className="mono">{d.ip}</td>
                <td className="mono extra mac">{d.mac}</td>
                <td className="extra">{d.vendor ?? <span className="quiet">{describeVendor(d)}</span>}</td>
                <td className="number">{isUp(d.status) && d.rtt !== null ? formatMs(d.rtt) : ''}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {rows.length === 0 && <p className="empty">Nessun dispositivo corrisponde.</p>}
    </section>
  );
}
