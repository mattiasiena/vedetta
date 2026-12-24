import { GUEST, HOUSE, type SimDevice } from './house';

export type Fault = 'ap-primo' | 'internet' | 'ospite';

/** Quanto ci mette un access point a riaccendersi, e ogni dispositivo a ricollegarsi. */
const BOOT_MS = 6_000;
const REJOIN_MS = 2_000;
/** Quanto ci mette un computer ad accendersi dopo il segnale. */
const WAKE_MS = 6_000;

/** La rete finta: risponde ai ping come farebbero i dispositivi veri. Non sa niente di stati e avvisi. */
export class World {
  readonly devices: SimDevice[] = [...HOUSE, GUEST].map((d) => ({ ...d }));
  private readonly byId = new Map(this.devices.map((d) => [d.id, d]));
  private readonly active = new Set<Fault>();
  private readonly lostLast = new Set<string>();
  private readonly wokenAt = new Map<string, number>();
  private apBackAt = -Infinity;

  constructor(private readonly start: number, private readonly random: () => number) {}

  isActive(fault: Fault) {
    return this.active.has(fault);
  }

  toggle(fault: Fault, at: number) {
    if (this.active.delete(fault)) {
      if (fault === 'ap-primo') this.apBackAt = at + BOOT_MS;
    } else {
      this.active.add(fault);
    }
  }

  wake(id: string, at: number) {
    this.wokenAt.set(id, at + WAKE_MS);
  }

  /** Lo collega a un altro apparato. */
  move(id: string, via: string) {
    this.byId.get(id)!.via = via;
  }

  /** Se tornerà in rete, nessuno lo riconoscerà. */
  forget(id: string) {
    const device = this.byId.get(id)!;
    Object.assign(device, { known: false, name: null, tag: null });
    for (const other of this.devices) if (other.via === id) other.via = device.via;
  }

  /** Millisecondi per la risposta, oppure null se non arriva. */
  ping(id: string, at: number): number | null {
    const device = this.byId.get(id);
    if (!device) return null;
    for (let hop: SimDevice | undefined = device; hop; hop = hop.via ? this.byId.get(hop.via) : undefined) {
      if (!this.isPowered(hop, at)) return null;
    }

    const offset = at - this.start;
    const trouble = device.trouble?.find((t) => offset >= t.from && offset < t.to);

    // Mai due perdite casuali di fila: una raffica sembrerebbe un dispositivo spento.
    if (!this.lostLast.has(id) && this.random() < (trouble?.loss ?? device.loss)) {
      this.lostLast.add(id);
      return null;
    }
    this.lostLast.delete(id);

    // Coda esponenziale: quasi sempre vicino alla latenza tipica, ogni tanto un picco.
    const delay = -Math.log(1 - this.random()) * device.jitter * 0.6;
    const extra = (trouble?.extraMs ?? 0) + (id === 'internet' && this.active.has('internet') ? 190 : 0);
    return Math.round((device.base + delay + extra * (0.85 + this.random() * 0.3)) * 10) / 10;
  }

  private isPowered(device: SimDevice, at: number): boolean {
    const offset = at - this.start;
    const woken = at >= (this.wokenAt.get(device.id) ?? Infinity);
    if (!woken && device.absent?.some((a) => offset >= a.from && offset < a.to)) return false;
    if (device.id === 'ospite') return this.active.has('ospite');
    if (device.id === 'ap-primo') return !this.active.has('ap-primo') && at >= this.apBackAt;
    if (device.via === 'ap-primo') {
      const turn = this.devices.filter((d) => d.via === 'ap-primo').indexOf(device) + 1;
      return at >= this.apBackAt + turn * REJOIN_MS;
    }
    return true;
  }
}
