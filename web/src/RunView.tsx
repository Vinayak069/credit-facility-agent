import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import type { Run, Term } from "./types";
import { FIELD_LABELS, MONEY_FIELDS, PERCENT_FIELDS, REASON_LABELS, money, pct, showValue } from "./format";

type Props = { run: Run; onUpdate: (r: Run) => void; onError: (e: string) => void };

export default function RunView({ run, onUpdate, onError }: Props) {
  const [agreement, setAgreement] = useState("");
  const [focusQuote, setFocusQuote] = useState<string | null>(null);

  useEffect(() => {
    api.agreement(run.id).then(setAgreement).catch(() => setAgreement(""));
    setFocusQuote(null);
  }, [run.id]);

  const rep = run.report;
  return (
    <div className="stack">
      <header className="run-header">
        <div>
          <h2>{run.agreement_name}</h2>
          <div className="muted small">
            {run.tape_name} · extractor: {run.extractor} · extraction {run.extract_seconds}s
            {run.usage && ` · ${run.usage.input_tokens.toLocaleString()} in / ${run.usage.output_tokens.toLocaleString()} out tokens`}
          </div>
        </div>
        {rep && (
          <a className="button secondary" href={`/api/runs/${run.id}/loans.csv`}>
            Download loan-level CSV
          </a>
        )}
      </header>

      {run.agent_error && <div className="banner error">Agent stopped: {run.agent_error}</div>}
      {run.missing.length > 0 && (
        <div className="banner warn">
          No borrowing base yet: {run.missing.map((f) => FIELD_LABELS[f] ?? f).join(", ")} not found. Enter them
          below and recompute.
        </div>
      )}

      {rep && <Summary run={run} />}

      <div className="two-col">
        <TermsReview run={run} onUpdate={onUpdate} onError={onError} onCite={setFocusQuote} />
        <AgreementViewer text={agreement} quote={focusQuote} />
      </div>

      {run.trace.length > 0 && <Trace run={run} />}
      {rep && <Loans run={run} />}
    </div>
  );
}

function Summary({ run }: { run: Run }) {
  const rep = run.report!;
  const cap = Math.min(rep.facility_limit, rep.borrowing_base);
  return (
    <>
      <div className="tiles">
        <Tile label="Borrowing base" value={money(rep.borrowing_base)} />
        <Tile
          label={rep.borrowing_base_deficiency > 0 ? "Borrowing base deficiency" : "Availability"}
          value={money(rep.borrowing_base_deficiency > 0 ? rep.borrowing_base_deficiency : rep.availability)}
          tone={rep.borrowing_base_deficiency > 0 ? "bad" : undefined}
        />
        <Tile label="Eligible pool" value={money(rep.eligible_balance)} sub={`${rep.counts.eligible} of ${rep.counts.loans} loans`} />
        <Tile
          label="Covenants"
          value={`${rep.covenants.filter((c) => c.passed).length} / ${rep.covenants.length} pass`}
          tone={rep.covenants.every((c) => c.passed) ? "good" : "bad"}
        />
      </div>
      <div className="two-col">
        <section className="card">
          <h3>Borrowing base waterfall</h3>
          <table className="waterfall">
            <tbody>
              <tr><td>Pool balance (rows that passed validation)</td><td>{money(rep.pool_balance)}</td></tr>
              {Object.entries(rep.ineligible_by_reason)
                .sort((a, b) => b[1] - a[1])
                .map(([k, v]) => (
                  <tr key={k} className="minus"><td>less ineligible: {REASON_LABELS[k] ?? k}</td><td>({money(v)})</td></tr>
                ))}
              <tr className="total"><td>Eligible pool balance</td><td>{money(rep.eligible_balance)}</td></tr>
              {rep.excess_concentrations.map((e) => (
                <tr key={e.kind + e.key} className="minus">
                  <td>less excess concentration: {e.kind} {e.key}</td><td>({money(e.excess)})</td>
                </tr>
              ))}
              <tr className="total"><td>Adjusted eligible balance</td><td>{money(rep.adjusted_eligible_balance)}</td></tr>
              <tr><td>× advance rate</td><td>{pct(rep.advance_rate, 1)}</td></tr>
              <tr className="total"><td>Borrowing base</td><td>{money(rep.borrowing_base)}</td></tr>
              <tr><td>lesser of borrowing base and facility limit ({money(rep.facility_limit)})</td><td>{money(cap)}</td></tr>
              <tr className="minus"><td>less outstanding advances</td><td>({money(rep.outstanding_advances)})</td></tr>
              <tr className="total"><td>Availability</td><td>{money(rep.availability)}</td></tr>
            </tbody>
          </table>
          {rep.counts.data_quality_flagged > 0 && (
            <p className="muted small">
              {rep.counts.data_quality_flagged} rows failed tape validation ({money(rep.dq_flagged_balance)}) and are
              excluded from the pool. Filter the loan table by "Data quality" to see why.
            </p>
          )}
        </section>
        <section className="card">
          <h3>Covenant tests</h3>
          {rep.covenants.map((c) => {
            const isFico = c.name.includes("FICO");
            const fmt = (x: number) => (isFico ? x.toFixed(1) : pct(x));
            return (
              <div key={c.name} className={`covenant ${c.passed ? "pass" : "fail"}`}>
                <div className="cov-name">{c.name}</div>
                <div className="cov-value">{fmt(c.value)}</div>
                <div className="muted small">
                  {c.direction === "max" ? "must not exceed" : "must be at least"} {fmt(c.threshold)} ·{" "}
                  <strong>{c.passed ? "PASS" : "BREACH"}</strong>
                </div>
              </div>
            );
          })}
        </section>
      </div>
    </>
  );
}

function Tile({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: "good" | "bad" }) {
  return (
    <div className={`tile ${tone ?? ""}`}>
      <div className="muted small">{label}</div>
      <div className="tile-value">{value}</div>
      {sub && <div className="muted small">{sub}</div>}
    </div>
  );
}

function toInput(field: string, t: Term): string {
  if (t.value === null || t.value === undefined) return "";
  if (Array.isArray(t.value)) return t.value.join(", ");
  if (PERCENT_FIELDS.has(field)) return String(+(t.value * 100).toFixed(6));
  return String(t.value);
}

function fromInput(field: string, s: string): unknown {
  if (field === "excluded_states") return s.split(",").map((x) => x.trim()).filter(Boolean);
  if (s.trim() === "") return null;
  const n = Number(s.replace(/[$,]/g, ""));
  return PERCENT_FIELDS.has(field) ? n / 100 : n;
}

function TermsReview({ run, onUpdate, onError, onCite }: Props & { onCite: (q: string) => void }) {
  const initial = useMemo(() => Object.fromEntries(run.terms.map((t) => [t.field, toInput(t.field, t)])), [run]);
  const [edits, setEdits] = useState<Record<string, string>>(initial);
  const [busy, setBusy] = useState(false);
  useEffect(() => setEdits(initial), [initial]);

  const changed = Object.keys(edits).filter((f) => edits[f] !== initial[f]);
  const recompute = async () => {
    const overrides: Record<string, unknown> = {};
    for (const f of changed) overrides[f] = fromInput(f, edits[f]);
    setBusy(true);
    try {
      onUpdate(await api.review(run.id, overrides));
    } catch (e) {
      onError(String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card">
      <div className="card-head">
        <h3>Extracted terms</h3>
        <button disabled={!changed.length || busy} onClick={recompute}>
          {busy ? "Recomputing…" : `Recompute${changed.length ? ` (${changed.length} edited)` : ""}`}
        </button>
      </div>
      <p className="muted small">
        Percent fields are entered as percents (85 = 85%). Click a quote to find it in the agreement.
      </p>
      <table className="terms">
        <thead>
          <tr><th>Term</th><th>Value</th><th>Evidence</th></tr>
        </thead>
        <tbody>
          {run.terms.map((t) => (
            <tr key={t.field}>
              <td>
                <div>{FIELD_LABELS[t.field] ?? t.field}</div>
                <Badge t={t} />
              </td>
              <td>
                <input
                  className={edits[t.field] !== initial[t.field] ? "edited" : ""}
                  value={edits[t.field] ?? ""}
                  placeholder="missing"
                  onChange={(e) => setEdits({ ...edits, [t.field]: e.target.value })}
                />
                <div className="muted small">
                  {PERCENT_FIELDS.has(t.field) ? "%" : MONEY_FIELDS.has(t.field) ? "USD" : ""} {showValue(t.field, t.value)}
                </div>
              </td>
              <td>
                {t.citation ? (
                  <button className="quote" onClick={() => onCite(t.citation!.quote)}>
                    <span className="sec">§ {t.citation.section_id}</span> “{t.citation.quote}”
                  </button>
                ) : (
                  <span className="muted small">{t.issues.join("; ") || "—"}</span>
                )}
                {t.citation && t.issues.length > 0 && <div className="muted small">{t.issues.join("; ")}</div>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {run.agent_notes && (
        <div className="notes">
          <strong>Agent notes for reviewer:</strong> {run.agent_notes}
        </div>
      )}
    </section>
  );
}

function Badge({ t }: { t: Term }) {
  if (t.source === "human") return <span className="badge human">entered by reviewer</span>;
  if (t.value === null) return <span className="badge bad">not found</span>;
  if (t.grounded && t.needs_review) return <span className="badge warn">cited · check</span>;
  if (t.grounded) return <span className="badge good">cited · {t.source}</span>;
  return <span className="badge warn">needs review</span>;
}

function AgreementViewer({ text, quote }: { text: string; quote: string | null }) {
  const markRef = useRef<HTMLElement>(null);
  const parts = useMemo(() => {
    if (!quote || !text) return null;
    const pattern = quote
      .trim()
      .split(/\s+/)
      .map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
      .join("\\s+");
    const m = new RegExp(pattern).exec(text);
    if (!m) return null;
    return [text.slice(0, m.index), m[0], text.slice(m.index + m[0].length)];
  }, [text, quote]);

  useEffect(() => {
    markRef.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [parts]);

  return (
    <section className="card">
      <h3>Agreement</h3>
      <pre className="agreement">
        {parts ? (
          <>
            {parts[0]}
            <mark ref={markRef}>{parts[1]}</mark>
            {parts[2]}
          </>
        ) : (
          text
        )}
      </pre>
    </section>
  );
}

function Trace({ run }: { run: Run }) {
  const [open, setOpen] = useState(false);
  const errors = run.trace.filter((s) => s.kind === "tool" && s.is_error).length;
  return (
    <section className="card">
      <div className="card-head">
        <h3>
          Agent trace <span className="muted small">{run.trace.length} steps · {errors} rejected tool calls</span>
        </h3>
        <button className="secondary" onClick={() => setOpen(!open)}>{open ? "Hide" : "Show"}</button>
      </div>
      {open && (
        <ol className="trace">
          {run.trace.map((s, i) =>
            s.kind === "text" ? (
              <li key={i} className="trace-text">{s.text}</li>
            ) : (
              <li key={i} className={s.is_error ? "trace-error" : ""}>
                <code>{s.tool}({JSON.stringify(s.input)})</code>
                <div className="muted small">→ {s.output}</div>
              </li>
            ),
          )}
        </ol>
      )}
    </section>
  );
}

function Loans({ run }: { run: Run }) {
  const rep = run.report!;
  const [reason, setReason] = useState("ALL_INELIGIBLE");
  const [q, setQ] = useState("");
  const reasons = useMemo(() => Array.from(new Set(rep.loans.flatMap((l) => l.reasons))).sort(), [rep]);
  const rows = rep.loans.filter(
    (l) =>
      (reason === "ALL" ||
        (reason === "ALL_INELIGIBLE" ? !l.eligible : reason === "ELIGIBLE" ? l.eligible : l.reasons.includes(reason))) &&
      (!q || l.loan_id.includes(q) || l.obligor_id.includes(q)),
  );
  return (
    <section className="card">
      <div className="card-head">
        <h3>Loans <span className="muted small">{rows.length.toLocaleString()} shown</span></h3>
        <div className="row">
          <input placeholder="loan or obligor id" value={q} onChange={(e) => setQ(e.target.value)} />
          <select value={reason} onChange={(e) => setReason(e.target.value)}>
            <option value="ALL_INELIGIBLE">All ineligible</option>
            <option value="ELIGIBLE">Eligible</option>
            <option value="ALL">All</option>
            {reasons.map((r) => <option key={r} value={r}>{REASON_LABELS[r] ?? r}</option>)}
          </select>
        </div>
      </div>
      <table className="loans">
        <thead>
          <tr><th>Loan</th><th>Obligor</th><th>State</th><th className="num">Balance</th><th>Why</th></tr>
        </thead>
        <tbody>
          {rows.slice(0, 200).map((l) => (
            <tr key={l.loan_id + l.obligor_id + l.outstanding_principal}>
              <td>{l.loan_id}</td>
              <td>{l.obligor_id}</td>
              <td>{l.state}</td>
              <td className="num">{money(l.outstanding_principal)}</td>
              <td>{l.eligible ? <span className="badge good">eligible</span> : l.detail.join("; ")}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length > 200 && <p className="muted small">First 200 rows. Download the CSV for all of them.</p>}
    </section>
  );
}
