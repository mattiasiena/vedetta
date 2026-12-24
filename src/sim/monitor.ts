import { isUp, type Cause, type Change, type Device, type EventKind, type Identity, type NetEvent } from '../model/network';

/** Ping persi di fila prima di dire che un dispositivo non risponde: uno solo può capitare. */
export const DOWN_AFTER = 3;
/** Risposte di fila prima di dire che è tornato. */
export const UP_AFTER = 2;
/** Tornato l'apparato da cui passa, quanti ping si aspettano prima di dare per spento anche lui. */
export const REJOIN_AFTER = 10;

/** Ping recenti su cui si misurano perdite e lentezza. */
const WINDOW = 20;
const LATENCY_WINDOW = 7;
const LOSS_LIMIT = 0.2;
/** Lento vuol dire più di quattro volte il suo solito, e comunque oltre 30 ms. */
const SLOW_FACTOR = 4;
const SLOW_MIN_MS = 30;
/** Per tornare normale deve scendere ben sotto il limite, così lo stato non va avanti e indietro. */
const BACK_TO_NORMAL = 0.6;

const EVENTS_KEPT = 200;

export interface Ping {
  identity: Identity;
  rtt: number | null;
  /** Vero se c'è anche senza aver risposto al ping. */
  silent?: boolean;
}

interface Track {
  lost: number;
  ok: number;
  recent: (number | null)[];
  /** Latenza abituale, imparata mentre tutto va bene. */
  usual: number | null;
}

const median = (values: number[]) => values.toSorted((a, b) => a - b)[values.length >> 1] ?? 0;

/** Trasforma i ping in stati e avvisi. Le stesse regole sono in server/vedetta/monitor.py. */
export class Monitor {
  readonly devices = new Map<string, Device>();
  readonly events: NetEvent[] = [];
  private readonly tracks = new Map<string, Track>();
  private nextEventId = 1;

  /** leftAfter: ping persi di fila prima di dire che un dispositivo non sorvegliato è uscito. */
  constructor(private readonly leftAfter = DOWN_AFTER) {}

  observe(at: number, pings: Ping[]) {
    // Prima chi sta a monte: se è lui il guasto, chi sta a valle va dichiarato isolato e non spento.
    const byId = new Map<string, Identity>([...pings.map((p) => [p.identity.id, p.identity] as const), ...this.devices]);
    const depth = (id: string | null): number => (id === null ? 0 : 1 + depth(byId.get(id)?.via ?? null));
    for (const ping of pings.toSorted((a, b) => depth(a.identity.id) - depth(b.identity.id))) this.update(at, ping);
  }

  change(id: string, change: Change, at: number) {
    const device = this.devices.get(id);
    if (!device) return;
    const next = { ...device, ...change };
    if (change.name !== undefined) next.known = true;
    // Chi non è sorvegliato non viene più giudicato: non deve restare segnato come lento.
    if (!next.watched && next.status === 'degraded') Object.assign(next, { status: 'online', cause: null });
    this.devices.set(id, next);
    if (next.known && !device.known) this.emit(at, id, 'recognised');
  }

  forget(id: string) {
    const device = this.devices.get(id);
    if (!device) return;
    this.devices.delete(id);
    this.tracks.delete(id);
    // Chi passava da lui ora passa da dove passava lui.
    for (const other of this.devices.values()) if (other.via === id) this.devices.set(other.id, { ...other, via: device.via });
    this.events.splice(0, this.events.length, ...this.events.filter((e) => e.deviceId !== id));
  }

  private update(at: number, { identity, rtt, silent = false }: Ping) {
    const here = rtt !== null || silent;
    const id = identity.id;
    let device = this.devices.get(id);
    if (!device) {
      if (!here) return;
      device = { ...identity, status: 'online', cause: null, since: at, firstSeen: at, rtt, silent, web: null, loss: 0 };
      this.tracks.set(id, { lost: 0, ok: 0, recent: [], usual: null });
      if (!identity.known) this.emit(at, id, 'new');
    }

    const track = this.tracks.get(id)!;
    if (!silent) track.recent.push(rtt);
    if (track.recent.length > WINDOW) track.recent.shift();
    if (here) { track.ok++; track.lost = 0; } else { track.lost++; track.ok = 0; }

    const next = { ...device, rtt, silent: here ? silent : device.silent };
    this.devices.set(id, next);

    const upstream = this.upstream(next);
    const cut = upstream.some((d) => !isUp(d.status));
    const set = (status: Device['status'], cause: Cause | null = null) => Object.assign(next, { status, cause, since: at });

    if (!here && isUp(next.status)) {
      if (cut) {
        set('unreachable');
      } else if (track.lost >= (next.watched ? DOWN_AFTER : this.leftAfter) && !upstream.some((d) => this.tracks.get(d.id)!.lost > 0)) {
        // Se anche chi sta a monte sta perdendo ping si aspetta: forse il guasto è il suo.
        this.goDown(at, next, set);
      }
    } else if (!here && next.status === 'unreachable') {
      if (cut) track.lost = 0;
      else if (track.lost >= REJOIN_AFTER) this.goDown(at, next, set);
    } else if (here && !isUp(next.status) && track.ok >= UP_AFTER) {
      if (next.status === 'offline') this.emit(at, id, next.watched ? 'up' : 'back', { lastedMs: at - next.since });
      set('online');
      track.recent = next.silent ? [] : track.recent.slice(-UP_AFTER);
    }

    next.loss = next.silent ? 0 : track.recent.filter((r) => r === null).length / track.recent.length;
    if (isUp(next.status) && next.watched && !next.silent) this.judgeQuality(at, next, track, set);
  }

  private judgeQuality(at: number, device: Device, track: Track, set: (s: Device['status'], c?: Cause | null) => void) {
    const answers = track.recent.filter((r) => r !== null).slice(-LATENCY_WINDOW);
    if (answers.length < LATENCY_WINDOW) return;
    const typical = median(answers);
    track.usual ??= typical;

    const slowLimit = Math.max(SLOW_MIN_MS, track.usual * SLOW_FACTOR);
    if (device.status === 'online') {
      const cause = typical > slowLimit ? 'latency' : track.recent.length === WINDOW && device.loss >= LOSS_LIMIT ? 'loss' : null;
      if (cause) {
        set('degraded', cause);
        this.emit(at, device.id, 'degraded', { cause });
      } else {
        track.usual += (typical - track.usual) * 0.01;
      }
    } else if (typical < slowLimit * BACK_TO_NORMAL && device.loss < LOSS_LIMIT / 2) {
      this.emit(at, device.id, 'recovered', { lastedMs: at - device.since });
      set('online');
    }
  }

  private goDown(at: number, device: Device, set: (s: Device['status']) => void) {
    const isolated = [...this.devices.values()].filter((d) => isUp(d.status) && this.upstream(d).includes(device)).length;
    set('offline');
    this.emit(at, device.id, device.watched ? 'down' : 'left', isolated ? { isolated } : {});
  }

  /** Gli apparati da attraversare per arrivare al dispositivo, dal più vicino a lui. */
  private upstream(device: Device): Device[] {
    const path: Device[] = [];
    for (let via = device.via; via; ) {
      const hop = this.devices.get(via);
      if (!hop) break;
      path.push(hop);
      via = hop.via;
    }
    return path;
  }

  private emit(at: number, deviceId: string, kind: EventKind, more: Partial<NetEvent> = {}) {
    this.events.unshift({ id: this.nextEventId++, at, deviceId, kind, ...more });
    if (this.events.length > EVENTS_KEPT) this.events.pop();
  }
}
