import { useEffect, useState } from "react";
import { api } from "./api";
import type { Run, RunSummary } from "./types";
import { money } from "./format";
import NewRun from "./NewRun";
import RunView from "./RunView";

export default function App() {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [current, setCurrent] = useState<Run | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = () => api.runs().then(setRuns).catch((e) => setError(String(e)));
  useEffect(() => {
    refresh();
    const m = /run=([\w-]+)/.exec(window.location.hash);
    if (m) open(m[1]);
  }, []);

  const open = (id: string) =>
    api
      .run(id)
      .then((r) => {
        setCurrent(r);
        setError(null);
        window.location.hash = `run=${r.id}`;
      })
      .catch((e) => setError(String(e)));

  return (
    <div className="layout">
      <aside>
        <h1>Credit Facility Agent</h1>
        <p className="muted small">Credit agreement + loan tape → cited terms → borrowing base</p>
        <button className="secondary wide" onClick={() => { setCurrent(null); window.location.hash = ""; }}>
          + New run
        </button>
        <h3>Recent runs</h3>
        <ul className="runs">
          {runs.map((r) => (
            <li key={r.id} className={current?.id === r.id ? "active" : ""} onClick={() => open(r.id)}>
              <div>{r.agreement_name}</div>
              <div className="muted small">
                {r.extractor} · {r.borrowing_base != null ? money(r.borrowing_base) : `${r.missing.length} terms missing`}
              </div>
            </li>
          ))}
          {!runs.length && <li className="muted small">No runs yet</li>}
        </ul>
      </aside>
      <main>
        {error && <div className="banner error">{error}</div>}
        {current ? (
          <RunView run={current} onUpdate={(r) => { setCurrent(r); refresh(); }} onError={setError} />
        ) : (
          <NewRun onDone={(r) => { setCurrent(r); setError(null); window.location.hash = `run=${r.id}`; refresh(); }} onError={setError} />
        )}
      </main>
    </div>
  );
}
