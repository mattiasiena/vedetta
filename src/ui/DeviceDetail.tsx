import { useState } from 'react';
import { displayName, isUp, type Device, type NetworkSource, type Range } from '../model/network';
import { DescribeForm } from './DescribeForm';
import { DeviceActions } from './DeviceActions';
import { describeStatus, describeVendor, formatDuration, formatMs, formatShare } from './format';
import { useHistory } from './hooks';
import { ToneIcon } from './icons';
import { LatencyChart } from './LatencyChart';

const RANGE_LABELS: Record<Range, string> = { '10m': '10 minuti', '1h': '1 ora', '24h': '24 ore' };

interface Props {
  source: NetworkSource;
  device: Device;
  devices: Device[];
  at: number;
  onForgotten: () => void;
}

export function DeviceDetail({ source, device, devices, at, onForgotten }: Props) {
  const [range, setRange] = useState<Range>('10m');
  const [editingId, setEditingId] = useState<string | null>(null);
  const history = useHistory(source, device.id, range, at);
  const name = displayName(device);
  const { text, tone } = describeStatus(device);
  const via = devices.find((d) => d.id === device.via);

  const points = history?.points ?? [];
  const answered = points.filter((p) => p.avg !== null);
  const sent = points.reduce((n, p) => n + p.sent, 0);
  const lost = points.reduce((n, p) => n + p.lost, 0);
  const average = answered.reduce((sum, p) => sum + p.avg! * (p.sent - p.lost), 0) / (sent - lost || 1);
  const stale = history !== null && (history.deviceId !== device.id || history.range !== range);

  const stranger = !device.known && isUp(device.status);
  const editing = device.known && editingId === device.id;
  // Chi ignora i ping non ha latenze da mostrare, a meno che prima rispondesse.
  const unmeasured = device.silent && history?.deviceId === device.id && points.length === 0;

  return (
    <div className="detail">
      <div className="detail-title">
        <h2>{name}</h2>
        {device.known && !editing && <button type="button" className="plain" onClick={() => setEditingId(device.id)}>Modifica</button>}
      </div>
      <p className="detail-status">
        <ToneIcon tone={tone} />
        <span>{text} <span className="quiet">da {formatDuration(at - device.since)}</span></span>
      </p>

      {(stranger || editing) && <DescribeForm key={device.id} source={source} device={device} devices={devices} at={at} onDone={() => setEditingId(null)} />}
      {!editing && <DeviceActions key={`actions ${device.id}`} source={source} device={device} devices={devices} onForgotten={onForgotten} />}

      {unmeasured && <p className="quiet">Questo dispositivo ignora i ping: si vede che è in rete, ma non quanto è veloce a rispondere.</p>}
      {!unmeasured && <>
      <div className="segmented" role="group" aria-label="Periodo del grafico">
        {(Object.keys(RANGE_LABELS) as Range[]).map((r) => (
          <button key={r} type="button" aria-pressed={r === range} onClick={() => setRange(r)}>{RANGE_LABELS[r]}</button>
        ))}
      </div>

      <div className={stale ? 'stale' : undefined}>
        {history && points.length > 0 && answered.length === 0 ? <p className="quiet">Nessuna risposta in questo periodo.</p> : <>
        {history && <LatencyChart label={name} points={points} range={history.range} at={at} watched={device.watched} />}
        <dl className="stats">
          <div><dt>Media</dt><dd>{answered.length ? formatMs(average) : 'nessuna'}</dd></div>
          <div><dt>Massima</dt><dd>{answered.length ? formatMs(Math.max(...answered.map((p) => p.max!))) : 'nessuna'}</dd></div>
          <div><dt>Persi</dt><dd>{sent ? formatShare(lost / sent) : 'nessuno'}</dd></div>
        </dl>
        </>}
      </div>
      </>}

      <dl className="facts">
        {device.tag && <div><dt>Gruppo</dt><dd>{device.tag}</dd></div>}
        <div><dt>IP</dt><dd className="mono">{device.ip}</dd></div>
        {device.mac && <div><dt>MAC</dt><dd className="mono">{device.mac}</dd></div>}
        {device.mac && <div><dt>Produttore</dt><dd>{device.vendor ?? describeVendor(device)}</dd></div>}
        {via && <div><dt>Collegato a</dt><dd>{displayName(via)}{device.link === 'wifi' ? ', in Wi-Fi' : device.link === 'wired' ? ', via cavo' : ''}</dd></div>}
      </dl>

      {device.known && (
        <label className="switch">
          <input type="checkbox" checked={device.watched} onChange={(e) => source.change(device.id, { watched: e.target.checked }).catch(() => { /* resta com'era */ })} />
          <span>Avvisami se ha problemi</span>
        </label>
      )}
    </div>
  );
}
