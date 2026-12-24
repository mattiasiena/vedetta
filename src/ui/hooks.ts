import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react';
import { RANGES, type HistoryPoint, type NetworkSource, type Range, type Snapshot } from '../model/network';

export function useSnapshot(source: NetworkSource) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [connected, setConnected] = useState(true);
  useEffect(() => source.subscribe(setSnapshot, setConnected), [source]);
  return { snapshot, connected };
}

/** Lo storico di un dispositivo. Mentre arriva quello nuovo resta visibile il precedente. */
export function useHistory(source: NetworkSource, deviceId: string, range: Range, at: number) {
  const [history, setHistory] = useState<{ deviceId: string; range: Range; points: HistoryPoint[] } | null>(null);
  const bucket = Math.floor(at / RANGES[range].bucketMs);
  useEffect(() => {
    let current = true;
    void source.history(deviceId, range).then((points) => {
      if (current) setHistory({ deviceId, range, points });
    }, () => { /* Connessione caduta: resta lo storico già letto, la dashboard lo dice in alto. */ });
    return () => { current = false; };
  }, [source, deviceId, range, bucket]);
  return history;
}

export function useMediaQuery(query: string): boolean {
  return useSyncExternalStore(
    (onChange) => {
      const media = matchMedia(query);
      media.addEventListener('change', onChange);
      return () => media.removeEventListener('change', onChange);
    },
    () => matchMedia(query).matches,
  );
}

/** Larghezza di un elemento, aggiornata quando cambia. Zero finché non è stata misurata. */
export function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const element = ref.current!;
    const measure = () => setWidth(element.clientWidth);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}
