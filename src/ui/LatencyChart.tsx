import { useState, type KeyboardEvent, type PointerEvent } from 'react';
import { RANGES, type HistoryPoint, type Range } from '../model/network';
import { formatMs, formatShare, formatTime, formatTimeSeconds } from './format';
import { useWidth } from './hooks';

const HEIGHT = 176;
const PLOT = { left: 38, right: 8, top: 12, bottom: 26 };
const TICK_MS: Record<Range, number> = { '10m': 2 * 60_000, '1h': 15 * 60_000, '24h': 6 * 60 * 60_000 };

interface Props {
  label: string;
  points: HistoryPoint[];
  range: Range;
  at: number;
  /** Per chi può uscire dalla rete, non rispondere non è un guasto. */
  watched: boolean;
}

export function LatencyChart({ label, points, range, at, watched }: Props) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [cursor, setCursor] = useState<number | null>(null);

  const { spanMs, bucketMs } = RANGES[range];
  const end = Math.floor(at / bucketMs) * bucketMs;
  const visible = points.filter((p) => p.at >= end - spanMs);
  const top = niceCeiling(Math.max(1, ...visible.map((p) => p.max ?? 0)));

  const plotWidth = Math.max(0, width - PLOT.left - PLOT.right);
  const floor = HEIGHT - PLOT.bottom;
  const x = (t: number) => PLOT.left + ((t - (end - spanMs)) / spanMs) * plotWidth;
  const y = (ms: number) => floor - (ms / top) * (floor - PLOT.top);

  const runs = splitRuns(visible, usualSpacing(visible, bucketMs));
  const line = runs.map((run) => 'M' + run.map((p) => `${x(p.at).toFixed(1)} ${y(p.avg!).toFixed(1)}`).join('L')).join('');
  const band = runs
    .map((run) => `M${run.map((p) => `${x(p.at).toFixed(1)} ${y(p.max!).toFixed(1)}`).join('L')}L${run.toReversed().map((p) => `${x(p.at).toFixed(1)} ${y(p.min!).toFixed(1)}`).join('L')}Z`)
    .join('');
  const losses = visible.filter((p) => p.lost > 0);

  const index = cursor === null ? null : Math.min(cursor, visible.length - 1);
  const current = index === null ? undefined : visible[index];

  const follow = (event: PointerEvent<HTMLDivElement>) => {
    const t = end - spanMs + ((event.clientX - event.currentTarget.getBoundingClientRect().left - PLOT.left) / plotWidth) * spanMs;
    let nearest = 0;
    visible.forEach((p, i) => { if (Math.abs(p.at - t) < Math.abs(visible[nearest]!.at - t)) nearest = i; });
    setCursor(nearest);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    const last = visible.length - 1;
    const from = index ?? last;
    const next = { ArrowLeft: from - 1, ArrowRight: from + 1, PageDown: from - 20, PageUp: from + 20, Home: 0, End: last }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    setCursor(Math.max(0, Math.min(last, next)));
  };

  const readout = current ? describePoint(current, range) : null;

  return (
    <div className="chart">
      <div
        className="plot"
        ref={ref}
        style={{ height: HEIGHT }}
        role="slider"
        tabIndex={0}
        aria-label={`Latenza di ${label}. Con le frecce si leggono i singoli valori`}
        aria-valuemin={0}
        aria-valuemax={Math.max(0, visible.length - 1)}
        aria-valuenow={index ?? Math.max(0, visible.length - 1)}
        aria-valuetext={readout ? `${readout.when}: ${readout.value}, ${readout.detail}` : 'Nessun valore scelto'}
        onPointerMove={follow}
        onPointerDown={follow}
        onPointerLeave={() => setCursor(null)}
        onBlur={() => setCursor(null)}
        onKeyDown={onKeyDown}
      >
        {width > 0 && (
          <svg width={width} height={HEIGHT} aria-hidden>
            {[0, top / 2, top].map((ms) => (
              <g key={ms}>
                <line className={ms === 0 ? 'axis' : 'grid'} x1={PLOT.left} x2={width - PLOT.right} y1={y(ms)} y2={y(ms)} />
                <text x={PLOT.left - 8} y={y(ms)} dy="0.35em" textAnchor="end">{String(ms).replace('.', ',')}</text>
              </g>
            ))}
            {timeTicks(end - spanMs, end, TICK_MS[range])
              .filter((t) => x(t) > PLOT.left + 14 && x(t) < width - PLOT.right - 16)
              .map((t) => <text key={t} x={x(t)} y={HEIGHT - 6} textAnchor="middle">{formatTime(t)}</text>)}
            <path className="band" d={band} />
            <path className="line" d={line} />
            {losses.map((p) => (
              <line
                key={p.at}
                className={watched ? 'loss' : 'loss loss-idle'}
                x1={x(p.at)} x2={x(p.at)} y1={floor} y2={floor - 4 - 10 * (p.lost / p.sent)}
              />
            ))}
            {current && (
              <>
                <line className="crosshair" x1={x(current.at)} x2={x(current.at)} y1={PLOT.top} y2={floor} />
                {current.avg !== null && <circle className="dot" cx={x(current.at)} cy={y(current.avg)} r="5" />}
              </>
            )}
          </svg>
        )}
        {current && readout && (
          <div className="tip" style={x(current.at) > width / 2 ? { right: width - x(current.at) + 12 } : { left: x(current.at) + 12 }}>
            <strong>{readout.value}</strong>
            <span>{readout.detail}</span>
            <span>{readout.when}</span>
          </div>
        )}
      </div>
      <p className="chart-key">
        <span><i className="key-line" />{range === '10m' ? 'Latenza in ms' : 'Latenza media in ms, con minimo e massimo'}</span>
        {losses.length > 0 && <span><i className={watched ? 'key-loss' : 'key-loss loss-idle'} />{watched ? 'Pacchetti persi' : 'Pacchetti persi o fuori rete'}</span>}
      </p>
    </div>
  );
}

function describePoint(p: HistoryPoint, range: Range) {
  const when = range === '10m' ? formatTimeSeconds(p.at) : `${formatTime(p.at)}`;
  if (p.avg === null) return { when, value: 'Nessuna risposta', detail: p.sent === 1 ? 'pacchetto perso' : `${p.sent} pacchetti persi` };
  const spread = p.sent > 1 ? `da ${formatMs(p.min!)} a ${formatMs(p.max!)}` : '';
  const lost = p.lost ? `${formatShare(p.lost / p.sent)} persi` : '';
  return { when, value: formatMs(p.avg), detail: [spread, lost].filter(Boolean).join(', ') || 'nessuna perdita' };
}

/** Ogni quanto arriva una misura: chi non è sorvegliato si controlla più di rado degli intervalli del grafico. */
function usualSpacing(points: HistoryPoint[], bucketMs: number): number {
  const gaps = points.slice(1).map((p, i) => p.at - points[i]!.at).sort((a, b) => a - b);
  return Math.max(bucketMs, gaps[gaps.length >> 1] ?? 0);
}

/** La linea si interrompe dove non è arrivata risposta: unire i punti inventerebbe dei valori. */
function splitRuns(points: HistoryPoint[], spacing: number): HistoryPoint[][] {
  const runs: HistoryPoint[][] = [];
  let previous: HistoryPoint | undefined;
  for (const p of points) {
    if (p.avg !== null) {
      if (previous?.avg != null && p.at - previous.at <= spacing * 1.5) runs.at(-1)!.push(p);
      else runs.push([p]);
    }
    previous = p;
  }
  // Un valore solo tra due perdite: un trattino, altrimenti non si vedrebbe.
  return runs.map((run) => (run.length === 1 ? [run[0]!, { ...run[0]!, at: run[0]!.at + 1 }] : run));
}

export function niceCeiling(value: number): number {
  const power = 10 ** Math.floor(Math.log10(value));
  return [1, 2, 4, 6, 10].map((n) => n * power).find((n) => n >= value)!;
}

/** Ore tonde nell'orario locale. */
function timeTicks(from: number, to: number, step: number): number[] {
  const zone = new Date(to).getTimezoneOffset() * 60_000;
  const ticks: number[] = [];
  for (let t = Math.ceil((from - zone) / step) * step + zone; t <= to; t += step) ticks.push(t);
  return ticks;
}
