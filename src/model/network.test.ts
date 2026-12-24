import { expect, it } from 'vitest';
import { possibleUplinks, type Device, type DeviceKind } from './network';

const device = (id: string, kind: DeviceKind, via: string | null) => ({ id, kind, via }) as Device;

it('non propone collegamenti che girano in tondo', () => {
  const net = [
    device('router', 'router', null), device('a', 'ap', 'router'), device('b', 'ap', 'a'),
    device('phone', 'phone', 'b'), device('tv', 'tv', 'router'),
  ];
  const uplinks = (id: string) => possibleUplinks(net.find((d) => d.id === id)!, net).map((d) => d.id);
  expect(uplinks('phone')).toEqual(['router', 'a', 'b']);
  expect(uplinks('a')).toEqual(['router']);
  expect(uplinks('b')).toEqual(['router', 'a']);
});
