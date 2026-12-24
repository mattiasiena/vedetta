import { describe, expect, it } from 'vitest';
import type { DeviceKind } from '../model/network';
import { narrowLayout, wideLayout, type MapLayout } from './mapLayout';

const node = (id: string, kind: DeviceKind, via: string | null) => ({ id, kind, via });
const many = (n: number, via: string | null) => Array.from({ length: n }, (_, i) => node(`d${i}`, 'phone', via));

/** Il router dietro lo switch, quattro dispositivi via cavo e due access point con i loro. */
const house = (upstairs: number) => [
  node('switch', 'switch', null), node('router', 'router', 'switch'), node('internet', 'internet', 'router'),
  ...['nas', 'pi', 'stampante', 'fisso'].map((id) => node(id, 'desktop', 'switch')),
  ...['terra', 'primo'].flatMap((ap, i) => [
    node(ap, 'ap', 'switch'), ...Array.from({ length: 4 + i * upstairs }, (_, n) => node(`${ap}-${n}`, 'phone', ap)),
  ]),
];

const networks = {
  'una casa con due access point': house(0),
  'linee di lunghezza diversa': house(1),
  'solo un router e 40 dispositivi': [node('router', 'router', null), node('internet', 'internet', 'router'), ...many(40, 'router')],
  'collegamenti sconosciuti': [node('router', 'router', null), ...many(6, null)],
  'access point senza nessuno': [node('switch', 'switch', null), node('ap', 'ap', 'switch')],
  'access point in cascata': [node('router', 'router', null), node('a', 'ap', 'router'), node('b', 'ap', 'a'), ...many(3, 'b')],
  'dispositivi attaccati al router oltre lo switch': [
    node('switch', 'switch', null), node('router', 'router', 'switch'), node('internet', 'internet', 'router'), ...many(3, 'router'),
  ],
};

function expectReadable({ stations, segments, width, height }: MapLayout, count: number, gapX: number, gapY: number) {
  expect(stations.map((s) => s.id).toSorted()).toEqual([...new Set(stations.map((s) => s.id))].toSorted());
  expect(stations).toHaveLength(count);
  expect(segments).toHaveLength(count - 1);
  for (const s of stations) {
    expect(s.x).toBeGreaterThan(0);
    expect(s.x).toBeLessThan(width);
    expect(s.y).toBeLessThan(height);
  }
  for (const [i, a] of stations.entries()) {
    for (const b of stations.slice(i + 1)) {
      const apart = Math.abs(a.x - b.x) >= gapX || Math.abs(a.y - b.y) >= gapY;
      expect(apart, `${a.id} e ${b.id} si sovrappongono`).toBe(true);
    }
  }
}

describe.each(Object.entries(networks))('mappa: %s', (_, devices) => {
  it.each([760, 960, 1240])('larga %i', (width) => {
    const layout = wideLayout(devices, width);
    expectReadable(layout, devices.length, 90, 150);
    // Titolo e numeri devono avere sempre abbastanza posto.
    expect(layout.room).toBeGreaterThanOrEqual(270);
    // Dove le linee si dividono, la salita non tocca i nomi: metà colonna più metà del suo spessore.
    for (const s of layout.stations) expect(Math.abs(s.x - layout.room)).toBeGreaterThanOrEqual(45 + 3.5);
  });
  it('stretta', () => {
    expectReadable(narrowLayout(devices, 340), devices.length, Infinity, 52);
  });
});

it('senza dispositivi non si rompe', () => {
  expect(wideLayout([], 900).stations).toEqual([]);
  expect(narrowLayout([], 340).stations).toEqual([]);
});
