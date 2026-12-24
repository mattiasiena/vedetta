import type { CSSProperties } from 'react';
import { isUp, displayName, type Device } from '../model/network';
import type { Verdict } from '../model/verdict';
import { describeStatus, formatMs, formatShare, shortReading } from './format';
import { useWidth } from './hooks';
import { KindIcon, ToneIcon } from './icons';
import { narrowLayout, wideLayout, type Segment } from './mapLayout';

/** Sotto questa larghezza le linee scendono invece di andare da sinistra a destra. */
const WIDE_FROM = 760;

interface Props {
  devices: Device[];
  verdict: Verdict;
  selectedId: string;
  onSelect: (id: string) => void;
  /** I dati sono fermi. */
  still: boolean;
}

export function NetworkMap({ devices, verdict, selectedId, onSelect, still }: Props) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const wide = width >= WIDE_FROM;
  const layout = wide ? wideLayout(devices, width) : narrowLayout(devices, width);
  const byId = new Map(devices.map((d) => [d.id, d]));
  // Una linea è Wi-Fi solo se lo sono tutti quelli che ci stanno sopra: su una rete vera spesso non si sa.
  const isWifi = ({ headId, toId }: Segment) =>
    byId.get(toId)?.link === 'wifi' && devices.every((d) => d.via !== headId || d.link !== null && (d.link === 'wifi' || d.kind === 'ap'));
  const segments = layout.segments
    .map((s) => ({ ...s, look: segmentLook(s, byId) }))
    // Prima i tratti con un problema: dove si sovrappongono, resta visibile quello che funziona.
    .sort((a, b) => Number(a.look === 'fine') - Number(b.look === 'fine'));

  return (
    <div className={`map ${wide ? 'map-wide' : 'map-narrow'}${still ? ' map-still' : ''}`} ref={ref} style={{ '--room': `${layout.room}px` } as CSSProperties}>
      <div className="verdict">
        <h1>{keepNumbers(verdict.title)}</h1>
        {verdict.notes.length > 0 && <p>{verdict.notes.slice(0, 3).join('. ')}.</p>}
      </div>

      {width > 0 && (
        <div className="lines" style={{ height: layout.height }}>
          <svg width={width} height={layout.height} aria-hidden>
            {segments.map((s) => (
              <g key={`${s.headId} ${s.toId}`} className={`segment segment-${s.look}`}>
                <path d={s.d} />
                {isWifi(s) && <path className="hollow" d={s.d} />}
              </g>
            ))}
          </svg>
          <ul>
            {layout.stations.map(({ id, x, y }) => {
              const device = byId.get(id)!;
              const { text, tone } = describeStatus(device);
              const problem = tone === 'warning' || tone === 'critical';
              return (
                <li key={id} style={{ left: x, top: y }}>
                  <button
                    type="button"
                    className={`station station-${tone}`}
                    aria-pressed={id === selectedId}
                    onClick={() => onSelect(id)}
                  >
                    <span className="stop">
                      <KindIcon kind={device.kind} />
                      {problem ? <ToneIcon tone={tone} /> : !device.known && <i className="new-badge" aria-hidden />}
                    </span>
                    <span className="station-name">{displayName(device)}</span>
                    <span className="station-reading">{shortReading(device)}</span>
                    <span className="sr-only">
                      {isUp(device.status) ? text : ''}{device.known ? '' : ', da riconoscere'}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      <Figures devices={devices} />
    </div>
  );
}

/** Un numero non resta mai da solo a fine riga. */
const keepNumbers = (text: string) => text.replace(/(\d+) /g, '$1\u00a0');

function segmentLook({ headId, toId }: Segment, byId: Map<string, Device>): 'fine' | 'slow' | 'broken' | 'dead' {
  const head = byId.get(headId)!;
  const to = byId.get(toId)!;
  if (!isUp(head.status)) return 'dead';
  if (to.status === 'offline' && to.watched) return 'broken';
  if (to.kind === 'internet' && to.status === 'degraded') return 'slow';
  return 'fine';
}

function Figures({ devices }: { devices: Device[] }) {
  const internet = devices.find((d) => d.kind === 'internet');
  const own = devices.filter((d) => d !== internet);
  const up = own.filter((d) => isUp(d.status));
  // Solo chi è sorvegliato: un telefono che riposa perde pacchetti anche quando la rete è perfetta.
  const measured = devices.filter((d) => isUp(d.status) && d.watched && !d.silent);
  const loss = measured.reduce((sum, d) => sum + d.loss, 0) / (measured.length || 1);
  return (
    <dl className="figures">
      <div>
        <dt>In rete</dt>
        <dd>{up.length}<small> su {own.length}</small></dd>
      </div>
      {internet && (
        <div>
          <dt>Internet</dt>
          <dd>{!isUp(internet.status) ? 'assente' : internet.rtt === null ? 'perso' : formatMs(internet.rtt)}</dd>
        </div>
      )}
      <div>
        <dt>Pacchetti persi</dt>
        <dd>{formatShare(loss)}</dd>
      </div>
    </dl>
  );
}
