import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { App, type Choice } from '../App';
import { LiveSource } from '../live/liveSource';

interface Me { name: string; networks: { id: string; name: string }[] }

const api = (path: string, body?: object) => fetch(new URL(`./api/${path}`, location.href), body && {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
});

/** Il sito online: chi entra vede le proprie reti, tutti gli altri solo la pagina di accesso. */
export function Gate() {
  /** Null se non si è entrati, undefined finché non si sa. */
  const [me, setMe] = useState<Me | null>();
  const [choices, setChoices] = useState<Choice[]>([]);

  const enter = async () => {
    const response = await api('me').catch(() => null);
    const found = response?.ok ? ((await response.json()) as Me) : null;
    setChoices((found?.networks ?? []).map(({ id, name }) => ({
      id, label: name, source: new LiveSource(new URL(`./api/networks/${id}/`, location.href)),
    })));
    setMe(found);
  };
  useEffect(() => void enter(), []);

  if (me === undefined) return <p className="waiting" role="status">Un momento…</p>;

  if (me) {
    const leave = async () => {
      await api('logout', {}).catch(() => { /* Si torna comunque alla pagina di accesso. */ });
      location.reload();
    };
    const account = <button type="button" className="plain" onClick={() => void leave()}>Esci</button>;
    if (choices.length > 0) return <App choices={choices} account={account} />;
    return (
      <Page action={account}>
        <h1>Ciao {me.name}, collega la tua rete</h1>
        <p>Sul computer di casa apri un terminale nella cartella di Vedetta e scrivi:</p>
        <p><code>npm run live -- --hub {location.origin}</code></p>
        <p>Ti chiederà lo stesso nome e la stessa password. Poi ricarica questa pagina.</p>
      </Page>
    );
  }

  return <Page><LoginForm onEntered={enter} /></Page>;
}

function Page({ action, children }: { action?: ReactNode; children: ReactNode }) {
  return (
    <>
      <header><p className="brand">Vedetta</p>{action && <div className="account">{action}</div>}</header>
      <main className="login">{children}</main>
    </>
  );
}

function LoginForm({ onEntered }: { onEntered: () => Promise<void> }) {
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setProblem(null);
    const response = await api('login', { name, password }).catch(() => null);
    if (response?.ok) return onEntered();
    setBusy(false);
    if (response?.status === 401 || response?.status === 429) {
      setPassword('');
      setProblem(((await response.json()) as { detail: string }).detail);
    } else {
      setProblem('Il server non risponde. Riprova tra poco.');
    }
  };

  return (
    <form className="login-form" onSubmit={(e) => void submit(e)}>
      <h1>Accedi alla tua rete</h1>
      <label htmlFor="login-name">Nome utente</label>
      <input
        id="login-name" name="username" value={name} onChange={(e) => setName(e.target.value)}
        autoComplete="username" autoCapitalize="none" spellCheck={false} maxLength={40} required
      />
      <label htmlFor="login-password">Password</label>
      <input
        id="login-password" name="password" type="password" value={password} onChange={(e) => setPassword(e.target.value)}
        autoComplete="current-password" maxLength={200} required
      />
      {problem && <p role="alert">{problem}</p>}
      <button type="submit" className="solid" disabled={busy}>{busy ? 'Controllo…' : 'Accedi'}</button>
    </form>
  );
}
