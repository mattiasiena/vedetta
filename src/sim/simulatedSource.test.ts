import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { RANGES, type Device, type Snapshot } from '../model/network';
import { summarise } from '../model/verdict';
import { SimulatedSource } from './simulatedSource';

const START = new Date('2026-03-10T15:00:00Z').getTime();

let source: SimulatedSource;
let last: Snapshot;
let stop: () => void;

const open = (seed?: number) => {
  source = new SimulatedSource(Date.now, seed);
  stop = source.subscribe((s) => { last = s; }, () => {});
};
const device = (id: string): Device => last.devices.find((d) => d.id === id)!;
const seconds = (n: number) => vi.advanceTimersByTime(n * 1000);
/** Gli avvisi arrivati dopo un certo momento, dal più vecchio. */
const since = (at: number) => last.events.filter((e) => e.at > at).map((e) => `${e.deviceId} ${e.kind}`).reverse();

beforeEach(() => { vi.useFakeTimers({ now: START }); open(); });
afterEach(() => { stop(); vi.useRealTimers(); });

describe('SimulatedSource', () => {
  it('all’apertura mostra una rete in funzione con due cose da guardare', () => {
    expect(last.devices).toHaveLength(17);
    expect(device('telecamera')).toMatchObject({ status: 'degraded', cause: 'loss' });
    expect(device('sconosciuto').known).toBe(false);
    expect(last.devices.filter((d) => d.status === 'offline' || d.status === 'unreachable').map((d) => d.id)).toEqual(['fisso']);
    expect(summarise(last.devices)).toMatchObject({
      title: 'Telecamera cortile perde pacchetti',
      notes: ['Un dispositivo da riconoscere'],
    });
  });

  it('racconta le ultime 24 ore, compresi i guasti già passati', () => {
    const past = last.events.map((e) => `${e.deviceId} ${e.kind}`);
    for (const event of ['nas degraded', 'nas recovered', 'internet down', 'internet up', 'telecamera degraded', 'sconosciuto new']) {
      expect(past).toContain(event);
    }
  });

  it.each(['10m', '1h', '24h'] as const)('ha lo storico completo e senza buchi per %s', async (range) => {
    const { spanMs, bucketMs } = RANGES[range];
    const points = await source.history('switch', range);
    expect(points.length).toBeGreaterThan((spanMs / bucketMs) * 0.98);
    seconds(120);
    const live = (await source.history('switch', range)).slice(-60);
    if (range === '10m') for (let i = 1; i < live.length; i++) expect(live[i]!.at - live[i - 1]!.at).toBe(bucketMs);
    expect(live.at(-1)!.at).toBeLessThanOrEqual(Date.now());
  });

  it('spento l’AP dà un solo avviso con i dispositivi isolati, e riacceso torna tutto', () => {
    const at = Date.now();
    source.scenarios.toggle('ap-primo');
    seconds(12);
    expect(since(at)).toEqual(['ap-primo down']);
    expect(summarise(last.devices).title).toBe('AP primo piano non risponde, 4 dispositivi isolati');
    source.scenarios.toggle('ap-primo');
    seconds(30);
    expect(since(at)).toEqual(['ap-primo down', 'ap-primo up']);
    expect(last.devices.filter((d) => d.status === 'unreachable')).toEqual([]);
  });

  it('nota Internet lento e poi tornato normale', () => {
    const at = Date.now();
    source.scenarios.toggle('internet');
    seconds(16);
    expect(summarise(last.devices).title).toBe('Internet risponde lentamente');
    source.scenarios.toggle('internet');
    seconds(16);
    expect(since(at)).toEqual(['internet degraded', 'internet recovered']);
  });

  it('nota chi si collega per la prima volta', async () => {
    const at = Date.now();
    source.scenarios.toggle('ospite');
    seconds(2);
    expect(since(at)).toEqual(['ospite new']);
    await source.change('ospite', { name: 'Tablet zia', kind: 'phone' });
    expect(device('ospite')).toMatchObject({ known: true, name: 'Tablet zia', kind: 'phone' });
  });

  it('accende un computer spento con il segnale di accensione', async () => {
    const at = Date.now();
    await source.wake('fisso');
    seconds(4);
    expect(device('fisso').status).toBe('offline');
    seconds(10);
    expect(device('fisso').status).toBe('online');
    expect(since(at)).toEqual(['fisso back']);
  });

  it('dimentica un dispositivo, che tornando è uno sconosciuto', async () => {
    await source.forget('fisso');
    expect(last.devices.some((d) => d.id === 'fisso')).toBe(false);
    expect(await source.history('fisso', '24h')).toEqual([]);
    const at = Date.now();
    await source.wake('fisso');
    seconds(12);
    expect(device('fisso')).toMatchObject({ known: false, name: null });
    expect(since(at)).toEqual(['fisso new']);
  });

  it('chi viene spostato su un altro access point ne segue la sorte', async () => {
    await source.change('telefono-luca', { via: 'ap-terra', link: 'wifi' });
    source.scenarios.toggle('ap-primo');
    seconds(12);
    expect(device('telefono-luca').status).toBe('online');
    expect(summarise(last.devices).title).toBe('AP primo piano non risponde, 3 dispositivi isolati');
  });

  it('mentre cerca lo dice', async () => {
    await source.search();
    expect(last.searching).toBe(true);
    seconds(3);
    expect(last.searching).toBe(false);
  });

  it('recupera il tempo perso se il browser ha sospeso la scheda', () => {
    vi.setSystemTime(START + 45 * 60_000);
    seconds(1);
    expect(Date.now() - last.at).toBeLessThan(2_000);
  });

  it('non dà falsi allarmi lasciandola aperta mezz’ora, qualunque sia il caso', () => {
    for (let seed = 1; seed <= 12; seed++) {
      stop();
      vi.setSystemTime(START);
      open(seed);
      const at = Date.now();
      seconds(30 * 60);
      const alarms = since(at).filter((e) => !e.startsWith('telefono-marta') && !e.startsWith('telecamera'));
      expect(alarms, `seme ${seed}`).toEqual([]);
      expect(device('telecamera').status, `seme ${seed}`).not.toBe('offline');
    }
  });
});
