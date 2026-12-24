import type { Change, NetworkSource, Range, Scenario, Snapshot } from '../model/network';
import { History } from './history';
import { HOUR, MINUTE } from './house';
import { Monitor } from './monitor';
import { createRandom } from './random';
import { World, type Fault } from './world';

export const TICK_MS = 2_000;
/** Quanto dura per finta una ricerca. */
const SEARCH_MS = 2_500;

const SCENARIOS: { id: Fault; start: string; stop: string }[] = [
  { id: 'ap-primo', start: 'Spegni l’AP del primo piano', stop: 'Riaccendi l’AP del primo piano' },
  { id: 'internet', start: 'Rallenta Internet', stop: 'Togli il rallentamento' },
  { id: 'ospite', start: 'Collega uno sconosciuto', stop: 'Scollega lo sconosciuto' },
];

/** Le ultime 24 ore non servono tutte ogni due secondi: più sono lontane, meno ping si simulano. */
const stepFor = (age: number) => (age > HOUR ? MINUTE : age > 10 * MINUTE ? 10_000 : TICK_MS);

export class SimulatedSource implements NetworkSource {
  private readonly world: World;
  private readonly monitor = new Monitor();
  private readonly histories = new Map<string, History>();
  private readonly listeners = new Set<(snapshot: Snapshot) => void>();
  private timer: ReturnType<typeof setInterval> | undefined;
  private at: number;
  private searching = false;

  constructor(private readonly now: () => number = Date.now, seed = 7) {
    const start = now();
    this.world = new World(start, createRandom(seed));
    this.at = Math.floor((start - 24 * HOUR) / MINUTE) * MINUTE;
    this.catchUp();
  }

  subscribe(onSnapshot: (snapshot: Snapshot) => void, onConnection: (connected: boolean) => void) {
    onConnection(true);
    this.listeners.add(onSnapshot);
    this.catchUp();
    onSnapshot(this.snapshot());
    this.timer ??= setInterval(() => { if (this.catchUp()) this.publish(); }, TICK_MS / 4);
    return () => {
      this.listeners.delete(onSnapshot);
      if (this.listeners.size === 0) {
        clearInterval(this.timer);
        this.timer = undefined;
      }
    };
  }

  async history(deviceId: string, range: Range) {
    return this.histories.get(deviceId)?.read(range) ?? [];
  }

  async change(deviceId: string, change: Change) {
    this.monitor.change(deviceId, change, this.at);
    if (change.via) this.world.move(deviceId, change.via);
    this.publish();
  }

  async forget(deviceId: string) {
    this.monitor.forget(deviceId);
    this.world.forget(deviceId);
    this.histories.delete(deviceId);
    this.publish();
  }

  async wake(deviceId: string) {
    this.world.wake(deviceId, this.at);
  }

  async search() {
    this.searching = true;
    this.publish();
    setTimeout(() => { this.searching = false; this.publish(); }, SEARCH_MS);
  }

  readonly scenarios = {
    list: (): Scenario[] => SCENARIOS.map((s) => ({ ...s, deviceId: s.id, active: this.world.isActive(s.id) })),
    toggle: (id: string) => {
      this.world.toggle(id as Fault, this.at);
      this.publish();
    },
  };

  /**
   * Porta la simulazione fino a adesso. Serve all'avvio, per creare le ultime 24 ore, e quando la scheda
   * torna in primo piano, perché nel frattempo il browser rallenta i timer.
   */
  private catchUp(): boolean {
    const now = this.now();
    let moved = false;
    for (;;) {
      const step = stepFor(now - this.at);
      const next = (Math.floor(this.at / step) + 1) * step;
      if (next > now) return moved;
      this.at = next;
      this.tick();
      moved = true;
    }
  }

  private tick() {
    const pings = this.world.devices.map((identity) => ({ identity, rtt: this.world.ping(identity.id, this.at) }));
    this.monitor.observe(this.at, pings);
    for (const { identity, rtt } of pings) {
      if (!this.monitor.devices.has(identity.id)) continue;
      let history = this.histories.get(identity.id);
      if (!history) this.histories.set(identity.id, (history = new History()));
      history.add(this.at, rtt);
    }
  }

  private snapshot(): Snapshot {
    return { at: this.at, network: 'Rete simulata', paused: false, searching: this.searching, devices: [...this.monitor.devices.values()], events: [...this.monitor.events] };
  }

  private publish() {
    const snapshot = this.snapshot();
    for (const listener of this.listeners) listener(snapshot);
  }
}
