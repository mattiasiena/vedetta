import { useState } from 'react';
import { canForget, canWake, displayName, isUp, type Device, type NetworkSource } from '../model/network';

interface Props {
  source: NetworkSource;
  device: Device;
  devices: Device[];
  onForgotten: () => void;
}

/** Cosa si può fare con un dispositivo, oltre a guardarlo. */
export function DeviceActions({ source, device, devices, onForgotten }: Props) {
  const [woken, setWoken] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const router = devices.find((d) => d.kind === 'router');
  const stranger = !device.known && isUp(device.status);

  const attempt = (action: Promise<void>, then: () => void) => {
    setProblem(null);
    action.then(then, (error: Error) => setProblem(error.message));
  };

  const wakeable = canWake(device);
  const forgettable = canForget(device);
  if (!device.web && !wakeable && !forgettable && !stranger) return null;

  return (
    <div className="actions">
      {stranger && (
        <p className="quiet">
          Se non lo riconosci, cambia la password del Wi-Fi o bloccalo dalla pagina del modem
          {router?.web ? <>, <a href={router.web} target="_blank" rel="noreferrer">{new URL(router.web).host}</a></> : null}.
        </p>
      )}
      {confirming ? (
        <>
          <p>Spariscono nome, eventi e storico di {displayName(device)}. Se torna in rete sarà segnalato come nuovo.</p>
          <div className="buttons">
            <button type="button" className="solid" onClick={() => attempt(source.forget(device.id), onForgotten)}>Dimentica</button>
            <button type="button" className="plain" onClick={() => setConfirming(false)}>Annulla</button>
          </div>
        </>
      ) : (
        <div className="buttons">
          {wakeable && <button type="button" className="outline" onClick={() => attempt(source.wake(device.id), () => setWoken(true))}>Accendi</button>}
          {device.web && <a className="outline" href={device.web} target="_blank" rel="noreferrer">Apri la sua pagina</a>}
          {forgettable && <button type="button" className="outline" onClick={() => setConfirming(true)}>Dimentica</button>}
        </div>
      )}
      <div role="status">
        {woken && wakeable && <p className="quiet">Segnale inviato. Se il dispositivo lo accetta, si accende entro un minuto.</p>}
        {problem && <p>{problem}</p>}
      </div>
    </div>
  );
}
