import { useState, type FormEvent } from 'react';
import { displayName, isFixed, possibleUplinks, type Change, type Device, type DeviceKind, type Link, type NetworkSource } from '../model/network';
import { formatWhen, KIND_NAMES } from './format';

interface Props { source: NetworkSource; device: Device; devices: Device[]; at: number; onDone: () => void }

/** Dà un nome a uno sconosciuto o corregge ciò che si sa di un dispositivo già noto. */
export function DescribeForm({ source, device, devices, at, onDone }: Props) {
  const [name, setName] = useState(device.name ?? (device.known ? device.hostname ?? '' : ''));
  const [kind, setKind] = useState(device.kind);
  const [tag, setTag] = useState(device.tag ?? '');
  const [via, setVia] = useState(device.via ?? '');
  const [link, setLink] = useState<Link>(device.link);
  const [problem, setProblem] = useState<string | null>(null);
  const tags = [...new Set(devices.flatMap((d) => d.tag ?? []))].sort((a, b) => a.localeCompare(b, 'it'));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) return;
    const change: Change = { name: name.trim() };
    if (!isFixed(device)) Object.assign(change, { kind, tag: tag.trim() || null, via, link });
    try {
      await source.change(device.id, change);
      onDone();
    } catch (error) {
      setProblem((error as Error).message);
    }
  };

  return (
    <form className="describe" onSubmit={(e) => void submit(e)}>
      {!device.known && <p>Mai visto prima delle {formatWhen(device.firstSeen, at)}. Se è tuo, dagli un nome.</p>}
      <div>
        <label htmlFor="describe-name">Nome</label>
        <input
          id="describe-name" value={name} onChange={(e) => setName(e.target.value)}
          placeholder="Presa cucina" autoComplete="off" maxLength={40} required
        />
      </div>
      {!isFixed(device) && <>
        <div>
          <label htmlFor="describe-kind">Tipo</label>
          <select id="describe-kind" value={kind} onChange={(e) => setKind(e.target.value as DeviceKind)}>
            {Object.entries(KIND_NAMES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="describe-tag">Gruppo</label>
          <input
            id="describe-tag" value={tag} onChange={(e) => setTag(e.target.value)} list="describe-tags"
            placeholder="Persona o stanza" autoComplete="off" maxLength={24}
          />
          <datalist id="describe-tags">{tags.map((t) => <option key={t} value={t} />)}</datalist>
        </div>
        <div>
          <label htmlFor="describe-via">Collegato a</label>
          <select id="describe-via" value={via} onChange={(e) => setVia(e.target.value)}>
            {possibleUplinks(device, devices).map((d) => <option key={d.id} value={d.id}>{displayName(d)}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="describe-link">Tramite</label>
          <select id="describe-link" value={link ?? ''} onChange={(e) => setLink((e.target.value || null) as Link)}>
            <option value="">Non so</option>
            <option value="wifi">Wi-Fi</option>
            <option value="wired">Cavo</option>
          </select>
        </div>
      </>}
      {problem && <p role="alert">Non è stato salvato. {problem}</p>}
      <div className="form-actions">
        <button type="submit" className="solid">{device.known ? 'Salva' : 'Riconosci'}</button>
        {device.known && <button type="button" className="plain" onClick={onDone}>Annulla</button>}
      </div>
    </form>
  );
}
