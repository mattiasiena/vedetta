import { useEffect, useRef, useState, type ReactNode } from 'react';
import { displayName, type NetworkSource } from './model/network';
import { explainStandstill, summarise } from './model/verdict';
import { DeviceDetail } from './ui/DeviceDetail';
import { DeviceTable } from './ui/DeviceTable';
import { EventLog } from './ui/EventLog';
import { formatTime, formatTimeSeconds } from './ui/format';
import { useMediaQuery, useSnapshot } from './ui/hooks';
import { NetworkMap } from './ui/NetworkMap';

export interface Choice { id: string; label: string; source: NetworkSource }

const REMEMBERED = 'vedetta-rete';

/** Se le reti sono più d'una, in alto si sceglie quale guardare. */
export function App({ choices }: { choices: Choice[] }) {
  const [id, setId] = useState(() => localStorage.getItem(REMEMBERED));
  const current = choices.find((c) => c.id === id) ?? choices[0]!;
  const choose = (next: string) => {
    localStorage.setItem(REMEMBERED, next);
    setId(next);
  };
  return (
    <Dashboard key={current.id} source={current.source}>
      {choices.length > 1 && (
        <div className="segmented" role="group" aria-label="Rete da guardare">
          {choices.map((c) => <button key={c.id} type="button" aria-pressed={c === current} onClick={() => choose(c.id)}>{c.label}</button>)}
        </div>
      )}
    </Dashboard>
  );
}

function Dashboard({ source, children }: { source: NetworkSource; children: ReactNode }) {
  const { snapshot, connected } = useSnapshot(source);
  const [chosenId, setChosenId] = useState<string | null>(null);
  const [sheetOpen, setSheetOpen] = useState(false);
  const besideMap = useMediaQuery('(min-width: 1120px)');
  const aside = useRef<HTMLElement>(null);

  if (!snapshot || snapshot.devices.length === 0) {
    return (
      <>
        <header><p className="brand">Vedetta</p>{children}</header>
        <div className="waiting" role="status">
          {connected ? <p>Cerco i dispositivi in rete…</p> : <>
            <h1>Vedetta non è in funzione</h1>
            <p>Apri un terminale nella cartella del progetto e scrivi <code>npm run live</code>. Questa pagina si collega da sola.</p>
          </>}
        </div>
      </>
    );
  }

  const { at, network, devices, events } = snapshot;
  const standstill = explainStandstill(snapshot, connected, formatTime(at));
  const verdict = standstill ?? summarise(devices);
  const selected =
    devices.find((d) => d.id === chosenId) ??
    devices.find((d) => d.kind === 'internet') ??
    devices[0]!;

  const select = (id: string) => {
    setChosenId(id);
    if (besideMap) aside.current?.scrollIntoView({ block: 'nearest' });
    else setSheetOpen(true);
  };
  const detail = <DeviceDetail source={source} device={selected} devices={devices} at={at} onForgotten={() => { setChosenId(null); setSheetOpen(false); }} />;
  const scenarios = source.scenarios;

  return (
    <>
      <header>
        <p className="brand">Vedetta</p>
        {children}
        {/* La rete simulata è già scritta sul pulsante che la sceglie. */}
        {!(children && source.scenarios) && <p className="quiet">{network}</p>}
        <p className="quiet updated">Aggiornato alle <time>{formatTimeSeconds(at)}</time></p>
      </header>

      <main>
        <div className="top">
          <div className="stage">
            <NetworkMap devices={devices} verdict={verdict} selectedId={selected.id} onSelect={select} still={standstill !== null} />
            {scenarios && (
              <section className="scenarios" aria-labelledby="scenarios-title">
                <h2 id="scenarios-title">Provoca un guasto</h2>
                <div>
                  {scenarios.list().map((s) => (
                    <button
                      key={s.id} type="button" className={s.active ? 'active' : undefined}
                      onClick={() => { scenarios.toggle(s.id); setChosenId(s.deviceId); }}
                    >
                      {s.active ? s.stop : s.start}
                    </button>
                  ))}
                </div>
              </section>
            )}
          </div>
          {besideMap && <aside ref={aside} aria-label={`Dettagli di ${displayName(selected)}`}>{detail}</aside>}
        </div>

        <div className="below">
          <EventLog events={events} devices={devices} at={at} onSelect={select} />
          <DeviceTable
            devices={devices} selectedId={selected.id} onSelect={select} searching={snapshot.searching}
            onSearch={standstill ? undefined : () => { source.search().catch(() => { /* Se il programma si è fermato, lo dice già il titolo. */ }); }}
          />
        </div>
      </main>

      {!besideMap && sheetOpen && (
        <Sheet label={`Dettagli di ${displayName(selected)}`} onClose={() => setSheetOpen(false)}>{detail}</Sheet>
      )}
      <p className="sr-only" role="status">{verdict.title}</p>
    </>
  );
}

/** Sugli schermi stretti i dettagli si aprono sopra la mappa, dal basso. */
function Sheet({ label, onClose, children }: { label: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    if (!dialog.open) dialog.showModal();
  }, []);
  return (
    <dialog
      ref={ref} className="sheet" aria-label={label} onClose={onClose}
      onClick={(e) => { if (e.target === e.currentTarget) e.currentTarget.close(); }}
    >
      <div className="sheet-body">
        <button type="button" className="plain sheet-close" onClick={() => ref.current!.close()}>Chiudi</button>
        {children}
      </div>
    </dialog>
  );
}
