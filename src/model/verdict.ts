import { displayName, isUp, type Device, type Snapshot } from './network';

export interface Verdict {
  title: string;
  /** Il resto delle cose da sapere, in ordine di importanza. */
  notes: string[];
  tone: 'ok' | 'warning' | 'critical' | 'idle';
  /** Il dispositivo di cui parla il titolo. */
  deviceId: string | null;
}

interface Finding { text: string; deviceId: string; tone: Verdict['tone'] }

const plural = (n: number, one: string, many: string) => (n === 1 ? one : many.replace('#', String(n)));

/** Quanti dispositivi sono isolati perché passano da questo. */
export function isolatedBehind(device: Device, devices: Device[]): number {
  const byId = new Map(devices.map((d) => [d.id, d]));
  const passesThrough = (d: Device): boolean =>
    d.via !== null && (d.via === device.id || (byId.has(d.via) && passesThrough(byId.get(d.via)!)));
  return devices.filter((d) => d.status === 'unreachable' && passesThrough(d)).length;
}

/** Dice in una frase come sta la rete, partendo dal problema più grave. */
export function summarise(devices: Device[]): Verdict {
  const down = devices.filter((d) => d.status === 'offline' && d.watched);
  const degraded = devices.filter((d) => d.status === 'degraded');
  const strangers = devices.filter((d) => !d.known && isUp(d.status));

  const findings: Finding[] = [
    ...down
      .map((device) => ({ device, isolated: isolatedBehind(device, devices) }))
      .sort((a, b) => b.isolated - a.isolated)
      .map(({ device, isolated }) => ({
        text: `${displayName(device)} non risponde` + (isolated ? plural(isolated, ', un dispositivo isolato', ', # dispositivi isolati') : ''),
        deviceId: device.id,
        tone: 'critical' as const,
      })),
    // Internet lento riguarda tutti, quindi viene prima.
    ...degraded
      .toSorted((a, b) => Number(b.kind === 'internet') - Number(a.kind === 'internet'))
      .map((device) => ({
        text: `${displayName(device)} ${device.cause === 'loss' ? 'perde pacchetti' : 'risponde lentamente'}`,
        deviceId: device.id,
        tone: 'warning' as const,
      })),
  ];
  if (strangers.length > 0) {
    findings.push({
      text: plural(strangers.length, 'Un dispositivo da riconoscere', '# dispositivi da riconoscere'),
      deviceId: strangers.at(-1)!.id,
      tone: 'warning',
    });
  }

  const [first, ...others] = findings;
  if (!first) return { title: 'Tutto risponde', notes: [], tone: 'ok', deviceId: null };
  return { title: first.text, notes: others.map((f) => f.text), tone: first.tone, deviceId: first.deviceId };
}

/** Quando i dati sono fermi conta solo dirlo: lo stato della rete potrebbe essere cambiato. */
export function explainStandstill({ paused }: Snapshot, connected: boolean, when: string): Verdict | null {
  if (!connected) {
    return { title: 'Vedetta non è in funzione', notes: [`Dati fermi alle ${when}`, 'Riprendono da soli quando riavvii il programma'], tone: 'idle', deviceId: null };
  }
  if (paused) {
    return { title: 'Controllo in pausa', notes: ['Questo computer non è collegato alla rete da controllare', `Dati fermi alle ${when}`], tone: 'idle', deviceId: null };
  }
  return null;
}
