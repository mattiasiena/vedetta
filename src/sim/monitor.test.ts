import { describe, expect, it } from 'vitest';
import type { Identity } from '../model/network';
import shared from '../../shared/monitor-cases.json';
import { Monitor } from './monitor';

type Answer = number | 'arp' | 'skip';
interface Case {
  name: string;
  leftAfter?: number;
  devices: (Partial<Identity> & { id: string })[];
  steps: { rounds: [number, Record<string, Answer>][]; events: object[]; devices?: Record<string, object> }[];
}

const identity = (more: Partial<Identity> & { id: string }): Identity => ({
  via: null, name: more.id, hostname: null, ip: '10.0.0.1', mac: null, vendor: null,
  kind: 'unknown', link: 'wired', tag: null, known: true, watched: true, ...more,
});

describe('Monitor, casi condivisi con il server', () => {
  it.each(shared.cases as unknown as Case[])('$name', ({ leftAfter, devices, steps }) => {
    const monitor = new Monitor(leftAfter);
    const net = devices.map(identity);
    let at = 0;
    for (const step of steps) {
      const before = monitor.events.length;
      for (const [times, answers] of step.rounds) {
        for (let i = 0; i < times; i++) {
          at += 1000;
          monitor.observe(at, net.filter((d) => answers[d.id] !== 'skip').map((d) => {
            const answer = answers[d.id];
            return { identity: d, rtt: typeof answer === 'number' ? answer : null, silent: answer === 'arp' };
          }));
        }
      }
      const fresh = monitor.events.slice(0, monitor.events.length - before).reverse();
      expect(fresh.map(({ id: _, at: __, ...rest }) => rest)).toEqual(step.events);
      for (const [id, expected] of Object.entries(step.devices ?? {})) expect(monitor.devices.get(id)).toMatchObject(expected);
    }
  });
});

describe('Monitor', () => {
  const start = (more: Partial<Identity> = {}) => {
    const monitor = new Monitor();
    const nas = identity({ id: 'nas', ...more });
    const ping = (times: number, rtt: number | null) => { for (let i = 0; i < times; i++) monitor.observe(i, [{ identity: nas, rtt }]); };
    return { monitor, ping };
  };

  it('dà nome e tipo, e avvisa del riconoscimento una volta sola', () => {
    const { monitor, ping } = start({ known: false, name: null });
    ping(2, 5);
    monitor.change('nas', { tag: 'Cucina' }, 9);
    expect(monitor.devices.get('nas')!.known).toBe(false);
    monitor.change('nas', { name: 'Presa' }, 10);
    monitor.change('nas', { name: 'Presa cucina', kind: 'speaker' }, 11);
    expect(monitor.events.map((e) => e.kind)).toEqual(['recognised', 'new']);
    expect(monitor.devices.get('nas')).toMatchObject({ known: true, name: 'Presa cucina', kind: 'speaker', tag: 'Cucina' });
  });

  it('smettendo di sorvegliarlo, un dispositivo lento non resta segnato come lento', () => {
    const { monitor, ping } = start();
    ping(20, 5);
    ping(10, 300);
    expect(monitor.devices.get('nas')!.status).toBe('degraded');
    monitor.change('nas', { watched: false }, 31);
    ping(1, 300);
    expect(monitor.devices.get('nas')).toMatchObject({ status: 'online', cause: null });
  });

  it('usa i collegamenti scelti da chi gestisce la rete, non quelli di partenza', () => {
    const net = [identity({ id: 'switch' }), identity({ id: 'ap', via: 'switch' }), identity({ id: 'tv', via: 'switch' })];
    const monitor = new Monitor();
    const round = (at: number, up: string[]) => monitor.observe(at, net.map((d) => ({ identity: d, rtt: up.includes(d.id) ? 1 : null })));
    for (let i = 0; i < 5; i++) round(i, ['switch', 'ap', 'tv']);
    monitor.change('tv', { via: 'ap' }, 5);
    for (let i = 5; i < 10; i++) round(i, ['switch']);
    expect(monitor.events).toHaveLength(1);
    expect(monitor.events[0]).toMatchObject({ deviceId: 'ap', kind: 'down', isolated: 1 });
  });

  it('dimenticando un apparato, chi passava da lui resta collegato', () => {
    const monitor = new Monitor();
    const net = [identity({ id: 'switch' }), identity({ id: 'ap', via: 'switch', known: false }), identity({ id: 'tv', via: 'ap' })];
    monitor.observe(1, net.map((d) => ({ identity: d, rtt: 1 })));
    monitor.forget('ap');
    expect([...monitor.devices.keys()]).toEqual(['switch', 'tv']);
    expect(monitor.devices.get('tv')!.via).toBe('switch');
    expect(monitor.events).toEqual([]);
  });
});
