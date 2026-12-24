import { displayName, isUp, type Device, type DeviceKind, type NetEvent } from '../model/network';

const oneDecimal = new Intl.NumberFormat('it-IT', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const integer = new Intl.NumberFormat('it-IT', { maximumFractionDigits: 0 });
const clock = new Intl.DateTimeFormat('it-IT', { hour: '2-digit', minute: '2-digit' });
const clockSeconds = new Intl.DateTimeFormat('it-IT', { hour: '2-digit', minute: '2-digit', second: '2-digit' });

export const formatMs = (ms: number) => `${ms < 9.95 ? oneDecimal.format(ms) : integer.format(ms)} ms`;
export const formatShare = (share: number) =>
  `${share > 0 && share < 0.0995 ? oneDecimal.format(share * 100) : integer.format(share * 100)}%`;
export const formatTime = (at: number) => clock.format(at);
export const formatTimeSeconds = (at: number) => clockSeconds.format(at);

export function formatDuration(ms: number): string {
  const seconds = Math.round(ms / 1000);
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest && hours < 10 ? `${hours} h ${rest} min` : `${hours} h`;
}

/** Ore e minuti, con "ieri" se serve. */
export function formatWhen(at: number, now: number): string {
  const sameDay = new Date(at).toDateString() === new Date(now).toDateString();
  return sameDay ? formatTime(at) : `ieri ${formatTime(at)}`;
}

export type Tone = 'ok' | 'warning' | 'critical' | 'idle';

export function describeStatus(device: Device): { text: string; tone: Tone } {
  switch (device.status) {
    case 'online': return { text: device.silent ? 'In rete' : 'Risponde', tone: 'ok' };
    case 'degraded': return { text: device.cause === 'loss' ? 'Perde pacchetti' : 'Lento', tone: 'warning' };
    case 'unreachable': return { text: 'Isolato', tone: 'idle' };
    case 'offline': return device.watched ? { text: 'Non risponde', tone: 'critical' } : { text: 'Non in rete', tone: 'idle' };
  }
}

/** La parola o il numero da mostrare accanto al nome, dove c'è poco posto. */
export function shortReading(device: Device): string {
  if (!isUp(device.status)) return describeStatus(device).text;
  if (device.rtt !== null) return formatMs(device.rtt);
  if (device.silent) return 'in rete';
  // Un telefono che riposa salta le risposte senza che ci sia un problema.
  return device.watched ? 'perso' : 'in attesa';
}

/** I tipi che si possono scegliere. Internet e il router li conosce già il programma. */
export const KIND_NAMES: Partial<Record<DeviceKind, string>> = {
  unknown: 'Altro', ap: 'Access point o ripetitore', camera: 'Telecamera', desktop: 'Computer fisso', laptop: 'Computer portatile',
  nas: 'NAS', phone: 'Telefono o tablet', printer: 'Stampante', server: 'Server', speaker: 'Altoparlante', switch: 'Switch',
  thermostat: 'Termostato', tv: 'TV', vacuum: 'Robot aspirapolvere',
};

export function describeEvent(event: NetEvent, device: Device | undefined): { text: string; tone: Tone } {
  const name = device ? displayName(device) : 'Un dispositivo';
  const after = event.lastedMs ? `, dopo ${formatDuration(event.lastedMs)}` : '';
  switch (event.kind) {
    case 'new': return { text: `${name} si è collegato per la prima volta`, tone: 'warning' };
    case 'recognised': return { text: `Hai riconosciuto ${name}`, tone: 'ok' };
    case 'down': {
      const n = event.isolated;
      return { text: `${name} non risponde${n ? (n === 1 ? ', un dispositivo isolato' : `, ${n} dispositivi isolati`) : ''}`, tone: 'critical' };
    }
    case 'up': return { text: `${name} risponde di nuovo${after}`, tone: 'ok' };
    case 'degraded': return { text: `${name} ${event.cause === 'loss' ? 'perde pacchetti' : 'risponde lentamente'}`, tone: 'warning' };
    case 'recovered': return { text: `${name} è tornato regolare${after}`, tone: 'ok' };
    case 'left': return { text: `${name} ha lasciato la rete`, tone: 'idle' };
    case 'back': return { text: `${name} è di nuovo in rete${after}`, tone: 'idle' };
  }
}

/** Perché non si sa chi l'ha prodotto. I telefoni inventano un MAC per ogni rete: lo dice il secondo bit del primo byte. */
export function describeVendor(device: Device): string {
  return device.mac && parseInt(device.mac.slice(0, 2), 16) & 2 ? 'MAC casuale' : 'Sconosciuto';
}
