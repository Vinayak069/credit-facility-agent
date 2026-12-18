"""Score an extractor on the synthetic eval set.

    python evals/run_evals.py --extractor rules
    python evals/run_evals.py --extractor agent            # needs ANTHROPIC_API_KEY, ~30 agent runs
    python evals/run_evals.py --extractor agent --limit 6  # cheaper smoke run
    python evals/run_evals.py --extractor agent --backend ollama --model qwen3:8b   # free, local

Metrics
  field accuracy   share of (document, field) pairs whose value equals the gold value
  doc accuracy     share of documents with every field right
  grounded         share of recorded fields whose quote passed the citation check
  wrong+grounded   fields with a valid citation but the wrong value (the dangerous kind)
  flagged          how many of those the multiple-numbers check sends to a human,
                   and how many correct fields it flags needlessly
  BB error         |borrowing base from extracted terms - from gold terms| / gold, on the
                   sample tape; a missing field means no borrowing base (counted separately)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cfa.agreement import Agreement  # noqa: E402
from cfa.engine import compute  # noqa: E402
from cfa.pipeline import extract_terms  # noqa: E402
from cfa.tape import parse_tape  # noqa: E402
from cfa.terms import FIELDS, FacilityTerms, assemble  # noqa: E402

PRICE_PER_MTOK = {"input": 4.0, "output": 20.0}  # claude-opus-5-5 list price, USD


def same(got, want) -> bool:
    if got is None:
        return False
    if isinstance(want, list):
        return sorted(got) == sorted(want)
    return abs(float(got) - float(want)) <= 1e-9 * max(1.0, abs(float(want)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extractor", choices=["rules", "agent"], default="rules")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--backend", choices=["anthropic", "ollama"], default=None,
                    help="model backend for the agent (default: $CFA_BACKEND or anthropic)")
    ap.add_argument("--model", default=None, help="model name for the chosen backend")
    args = ap.parse_args()

    ds = ROOT / "evals" / "dataset"
    gold = json.loads((ds / "gold.json").read_text())
    docs = sorted(gold)[: args.limit]
    loans = parse_tape((ROOT / "data" / "samples" / "consumer_loan_tape_2026-11-30.csv").read_text(),
                       as_of=date(2026, 11, 30))

    per_field = defaultdict(lambda: [0, 0])
    per_style = defaultdict(lambda: [0, 0])
    rows = []
    totals = defaultdict(float)
    client = None
    if args.extractor == "agent":
        from cfa.agent import make_client

        client = make_client(args.backend, args.model)
    t_start = time.time()
    for doc_id in docs:
        g = gold[doc_id]
        agreement = Agreement.parse((ds / f"{doc_id}.txt").read_text())
        ex = extract_terms(agreement, args.extractor, client)
        terms = ex["terms"]
        errors = []
        for f in FIELDS:
            want = g["terms"][f.name]
            if f.name == "excluded_states" and not want:
                ok = f.name not in terms or terms[f.name].value == []
            else:
                ok = f.name in terms and same(terms[f.name].value, want)
            per_field[f.name][0] += ok
            per_field[f.name][1] += 1
            if not ok:
                got = terms[f.name].value if f.name in terms else None
                errors.append({"field": f.name, "want": want, "got": got,
                               "grounded": bool(f.name in terms and terms[f.name].grounded),
                               "flagged": bool(f.name in terms and terms[f.name].needs_review)})
            elif f.name in terms and terms[f.name].needs_review:
                totals["correct_but_flagged"] += 1
            totals["recorded"] += f.name in terms
            totals["grounded"] += bool(f.name in terms and terms[f.name].grounded)
        doc_ok = not errors
        per_style[g["style"]][0] += doc_ok
        per_style[g["style"]][1] += 1

        gold_bb = compute(loans, FacilityTerms(**g["terms"])).borrowing_base
        typed, missing = assemble(terms)
        bb_err = abs(compute(loans, typed).borrowing_base - gold_bb) / gold_bb if typed else None
        if ex.get("usage"):
            totals["input_tokens"] += ex["usage"]["input_tokens"]
            totals["output_tokens"] += ex["usage"]["output_tokens"]
        rows.append({"doc": doc_id, "style": g["style"], "all_correct": doc_ok, "errors": errors,
                     "missing": missing, "bb_rel_error": bb_err, "agent_error": ex.get("error"),
                     "seconds": ex.get("seconds")})

    n_fields = sum(v[1] for v in per_field.values())
    correct = sum(v[0] for v in per_field.values())
    wrong_grounded = sum(1 for r in rows for e in r["errors"] if e["grounded"])
    wrong_flagged = sum(1 for r in rows for e in r["errors"] if e["grounded"] and e["flagged"])
    bb_errs = [r["bb_rel_error"] for r in rows if r["bb_rel_error"] is not None]
    summary = {
        "extractor": args.extractor,
        "model": getattr(client, "model", None),
        "documents": len(docs),
        "field_accuracy": round(correct / n_fields, 4),
        "doc_accuracy": round(sum(r["all_correct"] for r in rows) / len(rows), 4),
        "doc_accuracy_by_style": {s: f"{v[0]}/{v[1]}" for s, v in sorted(per_style.items())},
        "field_accuracy_by_field": {k: f"{v[0]}/{v[1]}" for k, v in per_field.items()},
        "grounded_share_of_recorded": round(totals["grounded"] / totals["recorded"], 4) if totals["recorded"] else None,
        "wrong_but_grounded_fields": wrong_grounded,
        "wrong_but_grounded_flagged_for_review": wrong_flagged,
        "correct_fields_flagged_for_review": int(totals["correct_but_flagged"]),
        "docs_without_borrowing_base": sum(1 for r in rows if r["bb_rel_error"] is None),
        "bb_rel_error_mean": round(sum(bb_errs) / len(bb_errs), 4) if bb_errs else None,
        "bb_rel_error_max": round(max(bb_errs), 4) if bb_errs else None,
        "docs_with_bb_error_over_1pct": sum(1 for e in bb_errs if e > 0.01),
        "wall_seconds": round(time.time() - t_start, 2),
    }
    if totals["input_tokens"]:
        summary["tokens"] = {"input": int(totals["input_tokens"]), "output": int(totals["output_tokens"])}
    if totals["input_tokens"] and type(client).__name__ == "AnthropicClient":
        summary["est_cost_usd"] = round(totals["input_tokens"] / 1e6 * PRICE_PER_MTOK["input"]
                                        + totals["output_tokens"] / 1e6 * PRICE_PER_MTOK["output"], 2)

    out = ROOT / "evals" / "results"
    out.mkdir(exist_ok=True)
    tag = args.extractor if args.extractor == "rules" else f"agent_{type(client).__name__.replace('Client', '').lower()}"
    (out / f"{tag}_summary.json").write_text(json.dumps(summary, indent=2))
    with open(out / f"{tag}_docs.jsonl", "w") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
