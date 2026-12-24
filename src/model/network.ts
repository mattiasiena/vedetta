/**
 * Il contratto tra la dashboard e chi le dà i dati. Lo rispettano la rete simulata (src/sim) e il programma
 * che controlla la rete vera (server, attraverso src/live): la dashboard conosce solo questo file.
 */

export type DeviceKind =
  | 'internet' | 'router' | 'switch' | 'ap'
  | 'nas' | 'server' | 'desktop' | 'laptop' | 'phone' | 'tv'
  | 'printer' | 'camera' | 'thermostat' | 'speaker' | 'vacuum' | 'unknown';

/**
 * online       risponde come al solito
 * degraded     risponde, ma lento o perdendo pacchetti
 * offline      non risponde
 * unreachable  non risponde perché è spento un apparato da cui passa: il guasto è altrove
 */
export type Status = 'online' | 'degraded' | 'offline' | 'unreachable';

export type Cause = 'latency' | 'loss';

/** Null se non si sa. */
export type Link = 'wired' | 'wifi' | null;

export interface Identity {
  id: string;
  name: string | null;
  hostname: string | null;
  ip: string;
  mac: string | null;
  vendor: string | null;
  kind: DeviceKind;
  /** L'apparato da attraversare per raggiungerlo partendo da chi controlla la rete. Null per il primo. */
  via: string | null;
  link: Link;
  /** Persona o stanza, scelta da chi gestisce la rete. */
  tag: string | null;
  /** Falso finché qualcuno non lo riconosce. */
  known: boolean;
  /** Vero se va sorvegliato: solo in quel caso la sua assenza o la sua lentezza sono un problema. */
  watched: boolean;
}

export interface Device extends Identity {
  status: Status;
  cause: Cause | null;
  /** Da quando è in questo stato. */
  since: number;
  firstSeen: number;
  /** Ultima risposta in millisecondi, null se non è arrivata. */
  rtt: number | null;
  /** Ignora i ping: si sa che c'è, ma non quanto è veloce. */
  silent: boolean;
  /** Indirizzo della sua pagina web, se ne ha una. */
  web: string | null;
  /** Quota di pacchetti persi tra gli ultimi inviati, da 0 a 1. */
  loss: number;
}

export type EventKind =
  | 'new' | 'recognised'
  | 'down' | 'up'
  | 'degraded' | 'recovered'
  | 'left' | 'back';

export interface NetEvent {
  id: number;
  at: number;
  deviceId: string;
  kind: EventKind;
  cause?: Cause;
  /** Quanti dispositivi sono rimasti isolati insieme a questo. */
  isolated?: number;
  /** Quanto è durato il problema che si chiude con questo evento. */
  lastedMs?: number;
}

/** Lo stato completo: così, dopo una disconnessione, basta il messaggio successivo per riallinearsi. */
export interface Snapshot {
  at: number;
  /** Quale rete è, come va mostrata a chi guarda. */
  network: string;
  /** Vero se il computer che controlla non è più collegato a quella rete: i dati sono fermi. */
  paused: boolean;
  /** Vero mentre è in corso una ricerca chiesta dalla dashboard. */
  searching: boolean;
  devices: Device[];
  /** Dal più recente al più vecchio. */
  events: NetEvent[];
}

export type Range = '10m' | '1h' | '24h';

export const RANGES: Record<Range, { spanMs: number; bucketMs: number }> = {
  '10m': { spanMs: 10 * 60_000, bucketMs: 2_000 },
  '1h': { spanMs: 60 * 60_000, bucketMs: 30_000 },
  '24h': { spanMs: 24 * 60 * 60_000, bucketMs: 10 * 60_000 },
};

export interface HistoryPoint {
  at: number;
  avg: number | null;
  min: number | null;
  max: number | null;
  sent: number;
  lost: number;
}

/** Un guasto che chi prova la demo può provocare. */
export interface Scenario {
  id: string;
  /** Il dispositivo su cui se ne vede l'effetto. */
  deviceId: string;
  start: string;
  stop: string;
  active: boolean;
}

/** Ciò che si può cambiare di un dispositivo. I campi che mancano restano come sono. */
export interface Change {
  name?: string;
  kind?: DeviceKind;
  tag?: string | null;
  via?: string;
  link?: Link;
  watched?: boolean;
}

export interface NetworkSource {
  /**
   * Chiama onSnapshot con lo stato attuale e poi a ogni novità, onConnection quando i dati smettono di arrivare
   * o ricominciano. Restituisce come smettere.
   */
  subscribe(onSnapshot: (snapshot: Snapshot) => void, onConnection: (connected: boolean) => void): () => void;
  history(deviceId: string, range: Range): Promise<HistoryPoint[]>;
  /** Dando un nome a uno sconosciuto lo si riconosce. */
  change(deviceId: string, change: Change): Promise<void>;
  /** Lo toglie dall'elenco con il suo storico. Se torna in rete sarà uno sconosciuto. */
  forget(deviceId: string): Promise<void>;
  /** Manda il segnale di accensione (Wake-on-LAN). Non dice se il dispositivo lo ha ascoltato. */
  wake(deviceId: string): Promise<void>;
  /** Cerca subito i dispositivi, senza aspettare la prossima ricerca. */
  search(): Promise<void>;
  /** Solo nella simulazione: su una rete vera i guasti arrivano da soli. */
  scenarios?: {
    list(): Scenario[];
    toggle(id: string): void;
  };
}

export const isUp = (status: Status) => status === 'online' || status === 'degraded';

export function displayName(device: Identity): string {
  return device.name ?? device.hostname ?? `${device.vendor ?? 'Dispositivo'} ${device.ip.split('.').at(-1)}`;
}

/** Gli apparati a cui si collegano gli altri. */
export const CARRIERS: ReadonlySet<DeviceKind> = new Set(['router', 'switch', 'ap']);

/** Internet e il router ci sono sempre: non si spostano e non si dimenticano. */
export const isFixed = (device: Identity) => device.kind === 'internet' || device.kind === 'router';

export const canForget = (device: Device) => device.status === 'offline' && !isFixed(device);

const WAKEABLE: ReadonlySet<DeviceKind> = new Set(['desktop', 'laptop', 'nas', 'server', 'tv', 'printer']);
export const canWake = (device: Device) => !isUp(device.status) && device.mac !== null && WAKEABLE.has(device.kind);

/** Dove può essere collegato un dispositivo: a qualunque apparato, tranne sé stesso e quelli che passano da lui. */
export function possibleUplinks(device: Device, devices: Device[]): Device[] {
  const byId = new Map(devices.map((d) => [d.id, d]));
  const passesThrough = (d: Device | undefined): boolean => d !== undefined && (d.id === device.id || passesThrough(byId.get(d.via ?? '')));
  return devices.filter((d) => (CARRIERS.has(d.kind) || d.id === device.via) && !passesThrough(d));
}
