import { useEffect, useState } from "react";
import { api } from "./api";
import type { Run } from "./types";

type Props = { onDone: (r: Run) => void; onError: (e: string) => void };

export default function NewRun({ onDone, onError }: Props) {
  const [samples, setSamples] = useState<{ agreements: string[]; tapes: string[] }>({ agreements: [], tapes: [] });
  const [agentAvailable, setAgentAvailable] = useState(false);
  const [agreementSample, setAgreementSample] = useState("");
  const [tapeSample, setTapeSample] = useState("");
  const [agreementFile, setAgreementFile] = useState<File | null>(null);
  const [tapeFile, setTapeFile] = useState<File | null>(null);
  const [extractor, setExtractor] = useState<"rules" | "agent">("rules");
  const [advances, setAdvances] = useState("0");
  const [asOf, setAsOf] = useState("2026-11-30");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.samples().then((s) => {
      setSamples(s);
      setAgreementSample(s.agreements[0] ?? "");
      setTapeSample(s.tapes[0] ?? "");
    });
    api.health().then((h) => setAgentAvailable(h.agent_available));
  }, []);

  const submit = async () => {
    const form = new FormData();
    form.set("extractor", extractor);
    form.set("outstanding_advances", advances || "0");
    if (asOf) form.set("as_of", asOf);
    if (agreementFile) form.set("agreement", agreementFile);
    else form.set("agreement_sample", agreementSample);
    if (tapeFile) form.set("tape", tapeFile);
    else form.set("tape_sample", tapeSample);
    setBusy(true);
    try {
      onDone(await api.create(form));
    } catch (e) {
      onError(String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card narrow">
      <h2>New borrowing base run</h2>
      <label>
        Credit agreement (.txt)
        <div className="row">
          <select value={agreementSample} onChange={(e) => setAgreementSample(e.target.value)} disabled={!!agreementFile}>
            {samples.agreements.map((a) => <option key={a}>{a}</option>)}
          </select>
          <input type="file" accept=".txt" onChange={(e) => setAgreementFile(e.target.files?.[0] ?? null)} />
        </div>
      </label>
      <label>
        Loan tape (.csv)
        <div className="row">
          <select value={tapeSample} onChange={(e) => setTapeSample(e.target.value)} disabled={!!tapeFile}>
            {samples.tapes.map((t) => <option key={t}>{t}</option>)}
          </select>
          <input type="file" accept=".csv" onChange={(e) => setTapeFile(e.target.files?.[0] ?? null)} />
        </div>
      </label>
      <div className="row">
        <label>
          Extractor
          <select value={extractor} onChange={(e) => setExtractor(e.target.value as "rules" | "agent")}>
            <option value="rules">Rule baseline (offline)</option>
            <option value="agent" disabled={!agentAvailable}>
              LLM agent {agentAvailable ? "" : "(server needs an API key or CFA_BACKEND=ollama)"}
            </option>
          </select>
        </label>
        <label>
          Outstanding advances (USD)
          <input type="number" min="0" value={advances} onChange={(e) => setAdvances(e.target.value)} />
        </label>
        <label>
          Tape as of
          <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} />
        </label>
      </div>
      <button onClick={submit} disabled={busy}>
        {busy ? (extractor === "agent" ? "Agent reading the agreement…" : "Running…") : "Run"}
      </button>
      <p className="muted small">
        Samples are synthetic. The model only turns legal text into cited fields; every number in the report is
        computed by deterministic code.
      </p>
    </section>
  );
}
