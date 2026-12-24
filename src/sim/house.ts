import type { Identity } from '../model/network';

export const HOUR = 60 * 60_000;
export const MINUTE = 60_000;

/** Un intervallo in millisecondi rispetto all'apertura della pagina: negativo è il passato. */
interface Span { from: number; to: number }

export interface SimDevice extends Identity {
  /** Latenza tipica e quanto oscilla, in millisecondi. */
  base: number;
  jitter: number;
  /** Probabilità di perdere un pacchetto. */
  loss: number;
  /** Quando non è in rete. */
  absent?: Span[];
  /** Quando è più lento o più inaffidabile del solito. */
  trouble?: (Span & { extraMs?: number; loss?: number })[];
}

const device = (
  id: string,
  name: string | null,
  kind: Identity['kind'],
  host: string,
  via: string | null,
  mac: string | null,
  vendor: string | null,
  rest: Partial<SimDevice> & Pick<SimDevice, 'base' | 'jitter'>,
): SimDevice => ({
  id, name, kind, via, mac, vendor,
  ip: host.includes('.') ? host : `192.168.10.${host}`,
  hostname: null,
  link: via === 'ap-terra' || via === 'ap-primo' ? 'wifi' : 'wired',
  known: true,
  watched: false,
  tag: null,
  loss: 0.002,
  ...rest,
});

/**
 * Una casa inventata. Chi controlla la rete è collegato allo switch: per questo lo switch è il primo
 * e il router si raggiunge attraverso di lui, come Internet attraverso il router.
 */
export const HOUSE: SimDevice[] = [
  device('switch', 'Switch', 'switch', '2', null, '48:8F:5A:21:0C:7E', 'MikroTik', { base: 0.3, jitter: 0.1, watched: true }),
  device('router', 'Router', 'router', '1', 'switch', '48:8F:5A:9B:44:10', 'MikroTik', { base: 0.5, jitter: 0.2, watched: true }),
  device('internet', 'Internet', 'internet', '1.1.1.1', 'router', null, null, {
    base: 12, jitter: 3, watched: true, loss: 0.004, link: null,
    absent: [{ from: -5.2 * HOUR, to: -5 * HOUR }],
  }),

  device('nas', 'NAS', 'nas', '10', 'switch', '00:11:32:A4:5D:09', 'Synology', {
    base: 0.6, jitter: 0.2, watched: true,
    trouble: [{ from: -9 * HOUR, to: -8.2 * HOUR, extraMs: 45 }],
  }),
  device('pi', 'Raspberry Pi', 'server', '11', 'switch', 'DC:A6:32:7F:18:E2', 'Raspberry Pi', { base: 0.4, jitter: 0.1, watched: true }),
  device('stampante', 'Stampante', 'printer', '20', 'switch', '00:80:77:3C:B1:56', 'Brother', { base: 1.8, jitter: 0.8 }),
  device('fisso', 'Fisso studio', 'desktop', '31', 'switch', '00:14:22:6E:90:AB', 'Dell', {
    base: 0.5, jitter: 0.2, tag: 'Studio', absent: [{ from: -30 * HOUR, to: -6.5 * HOUR }, { from: -0.7 * HOUR, to: Infinity }],
  }),

  device('ap-terra', 'AP piano terra', 'ap', '3', 'switch', '24:5A:4C:11:72:D0', 'Ubiquiti', { base: 0.8, jitter: 0.3, watched: true }),
  device('tv', 'TV salotto', 'tv', '40', 'ap-terra', '8C:79:F5:02:6B:3D', 'Samsung', {
    base: 4, jitter: 3, tag: 'Salotto', absent: [{ from: -30 * HOUR, to: -3.4 * HOUR }],
  }),
  device('portatile-marta', 'Portatile Marta', 'laptop', '51', 'ap-terra', 'F0:18:98:5A:C3:27', 'Apple', { base: 5, jitter: 4, tag: 'Marta' }),
  device('telefono-marta', 'Telefono Marta', 'phone', '52', 'ap-terra', 'A6:1D:73:0E:F9:48', null, {
    base: 7, jitter: 7, tag: 'Marta', absent: [{ from: -11 * HOUR, to: -2.3 * HOUR }, { from: 6 * MINUTE, to: 9 * MINUTE }],
  }),
  device('sconosciuto', null, 'unknown', '77', 'ap-terra', '24:0A:C4:3F:A2:1C', 'Espressif', {
    base: 6, jitter: 5, hostname: 'ESP_3FA21C', known: false, absent: [{ from: -30 * HOUR, to: -14 * MINUTE }],
  }),

  device('ap-primo', 'AP primo piano', 'ap', '4', 'switch', '24:5A:4C:11:75:8A', 'Ubiquiti', { base: 0.8, jitter: 0.3, watched: true }),
  device('portatile-luca', 'Portatile Luca', 'laptop', '61', 'ap-primo', '3C:A9:F4:B0:16:6D', 'Intel', { base: 4, jitter: 4, tag: 'Luca' }),
  device('telefono-luca', 'Telefono Luca', 'phone', '62', 'ap-primo', 'D2:58:0B:94:7C:E1', null, {
    base: 7, jitter: 7, tag: 'Luca', absent: [{ from: -10 * HOUR, to: -1.2 * HOUR }],
  }),
  device('termostato', 'Termostato', 'thermostat', '70', 'ap-primo', 'F4:F5:D8:62:0A:B7', 'Google', { base: 9, jitter: 5, watched: true }),
  device('telecamera', 'Telecamera cortile', 'camera', '71', 'ap-primo', 'EC:71:DB:48:D3:05', 'Reolink', {
    base: 11, jitter: 6, watched: true, trouble: [{ from: -2.6 * HOUR, to: Infinity, extraMs: 6, loss: 0.36 }],
  }),
];

/** Entra in rete solo quando lo decide chi prova la demo. */
export const GUEST: SimDevice = device('ospite', null, 'unknown', '83', 'ap-terra', '7E:42:C9:15:D8:30', null, {
  base: 8, jitter: 7, known: false,
});
