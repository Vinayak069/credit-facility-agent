"""HTTP API and static file server for the review UI.

Run:  uvicorn cfa.api:app --reload
"""
from __future__ import annotations

import csv
import io
import os
from datetime import date
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .pipeline import apply_overrides, evaluate, run
from .store import RunStore
from .tape import TapeError
from .terms import ExtractedTerm

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "data" / "samples"
WEB_DIST = ROOT / "web" / "dist"

app = FastAPI(title="Credit Facility Agent")
store = RunStore(os.environ.get("CFA_DB", str(ROOT / "runs.db")))


def _agent_available() -> bool:
    if os.environ.get("CFA_BACKEND") == "ollama":
        return True
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                or os.environ.get("CFA_AGENT_ENABLED"))


@app.get("/api/health")
def health():
    return {"ok": True, "agent_available": _agent_available()}


@app.get("/api/samples")
def samples():
    agreements = sorted(p.name for p in SAMPLES.glob("*.txt"))
    tapes = sorted(p.name for p in SAMPLES.glob("*.csv"))
    return {"agreements": agreements, "tapes": tapes}


@app.get("/api/samples/{name}", response_class=PlainTextResponse)
def sample_file(name: str):
    path = (SAMPLES / name).resolve()
    if path.parent != SAMPLES.resolve() or not path.exists():
        raise HTTPException(404, "no such sample")
    return path.read_text()


def _read_input(upload: UploadFile | None, sample: str | None, kind: str) -> tuple[str, str]:
    if upload is not None and upload.filename:
        raw = upload.file.read()
        if len(raw) > 20_000_000:
            raise HTTPException(413, f"{kind} file is larger than 20 MB")
        try:
            return upload.filename, raw.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(400, f"{kind} must be UTF-8 text") from None
    if sample:
        return sample, sample_file(sample)
    raise HTTPException(400, f"provide a {kind} file or choose a sample")


@app.post("/api/runs")
def create_run(
    extractor: str = Form("rules"),
    outstanding_advances: float = Form(0.0),
    as_of: str | None = Form(None),
    agreement_sample: str | None = Form(None),
    tape_sample: str | None = Form(None),
    agreement: UploadFile | None = File(None),
    tape: UploadFile | None = File(None),
):
    if extractor not in ("rules", "agent"):
        raise HTTPException(400, "extractor must be 'rules' or 'agent'")
    if extractor == "agent" and not _agent_available():
        raise HTTPException(400, "agent extractor needs ANTHROPIC_API_KEY, or CFA_BACKEND=ollama for a local model")
    a_name, a_text = _read_input(agreement, agreement_sample, "agreement")
    t_name, t_text = _read_input(tape, tape_sample, "tape")
    try:
        as_of_d = date.fromisoformat(as_of) if as_of else None
        result = run(a_text, t_text, extractor, outstanding_advances=outstanding_advances, as_of=as_of_d)
    except TapeError as e:
        raise HTTPException(400, f"tape error: {e}") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    result["outstanding_advances"] = outstanding_advances
    result["as_of"] = as_of
    run_id = store.add(a_name, t_name, extractor, a_text, t_text, result)
    return {"id": run_id, **result}


@app.get("/api/runs")
def list_runs():
    return store.list()


def _get(run_id: str) -> dict:
    rec = store.get(run_id)
    if rec is None:
        raise HTTPException(404, "run not found")
    return rec


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    rec = _get(run_id)
    return {"id": rec["id"], "created_at": rec["created_at"], "agreement_name": rec["agreement_name"],
            "tape_name": rec["tape_name"], **rec["result"]}


@app.get("/api/runs/{run_id}/agreement", response_class=PlainTextResponse)
def run_agreement(run_id: str):
    return _get(run_id)["agreement_text"]


class Review(BaseModel):
    overrides: dict[str, object] = {}
    outstanding_advances: float | None = None


@app.post("/api/runs/{run_id}/review")
def review(run_id: str, body: Review):
    """Recompute with reviewer edits. Extraction is not re-run; edits are recorded as human-entered."""
    rec = _get(run_id)
    res = rec["result"]
    extracted = {k: ExtractedTerm(**v) for k, v in res.get("extracted", {}).items()}
    try:
        terms = apply_overrides(extracted, body.overrides)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    adv = body.outstanding_advances if body.outstanding_advances is not None else res.get("outstanding_advances", 0.0)
    as_of = date.fromisoformat(res["as_of"]) if res.get("as_of") else None
    res.update(evaluate(rec["tape_text"], terms, adv, as_of))
    res["outstanding_advances"] = adv
    res["overrides"] = body.overrides
    store.update_result(run_id, res)
    return {"id": run_id, **res}


@app.get("/api/runs/{run_id}/loans.csv", response_class=PlainTextResponse)
def loans_csv(run_id: str):
    rep = _get(run_id)["result"].get("report")
    if not rep:
        raise HTTPException(409, "run has no report (terms missing)")
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["loan_id", "obligor_id", "state", "outstanding_principal", "eligible", "reasons", "detail"])
    for l in rep["loans"]:
        w.writerow([l["loan_id"], l["obligor_id"], l["state"], l["outstanding_principal"], l["eligible"],
                    "|".join(l["reasons"]), "; ".join(l["detail"])])
    return PlainTextResponse(buf.getvalue(), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename=loans_{run_id}.csv"})


if WEB_DIST.exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "not found")
        return FileResponse(WEB_DIST / "index.html")
