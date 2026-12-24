import type { Change, HistoryPoint, NetworkSource, Range, Snapshot } from '../model/network';

const RETRY_MS = 2_000;
/** Il programma manda lo stato ogni due secondi: se tace così a lungo, la connessione è morta senza dirlo. */
const SILENCE_MS = 15_000;

/** La rete vera, attraverso il programma in server/. */
export class LiveSource implements NetworkSource {
  constructor(private readonly base = new URL('./api/', location.href)) {}

  subscribe(onSnapshot: (snapshot: Snapshot) => void, onConnection: (connected: boolean) => void) {
    let socket: WebSocket;
    let retry: ReturnType<typeof setTimeout>;
    let silence: ReturnType<typeof setTimeout>;
    let stopped = false;

    const connect = () => {
      const url = new URL('live', this.base);
      url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
      socket = new WebSocket(url);
      const listenForSilence = () => {
        clearTimeout(silence);
        silence = setTimeout(() => socket.close(), SILENCE_MS);
      };
      listenForSilence();
      socket.onmessage = (event: MessageEvent<string>) => {
        if (stopped) return;
        listenForSilence();
        onConnection(true);
        onSnapshot(JSON.parse(event.data) as Snapshot);
      };
      socket.onclose = () => {
        clearTimeout(silence);
        if (stopped) return;
        onConnection(false);
        retry = setTimeout(connect, RETRY_MS);
      };
    };
    connect();

    return () => {
      stopped = true;
      clearTimeout(retry);
      clearTimeout(silence);
      socket.close();
    };
  }

  async history(deviceId: string, range: Range): Promise<HistoryPoint[]> {
    const response = await this.request(`devices/${encodeURIComponent(deviceId)}/history?range=${range}`);
    return (await response.json()) as HistoryPoint[];
  }

  async change(deviceId: string, change: Change) {
    await this.request(`devices/${encodeURIComponent(deviceId)}`, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(change),
    });
  }

  async forget(deviceId: string) {
    await this.request(`devices/${encodeURIComponent(deviceId)}`, { method: 'DELETE' });
  }

  async wake(deviceId: string) {
    await this.request(`devices/${encodeURIComponent(deviceId)}/wake`, { method: 'POST' });
  }

  async search() {
    await this.request('search', { method: 'POST' });
  }

  /** Se non riesce, il messaggio dell'errore è scritto per chi usa la dashboard. */
  private async request(path: string, init?: RequestInit): Promise<Response> {
    const response = await fetch(new URL(path, this.base), init).catch(() => null);
    if (response?.ok) return response;
    // Con 409 il programma spiega perché non si può fare.
    if (response?.status === 409) throw new Error(((await response.json()) as { detail: string }).detail);
    throw new Error('Il programma non risponde. Riprova tra poco.');
  }
}
