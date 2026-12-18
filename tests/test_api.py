import os
import tempfile

import pytest

os.environ["CFA_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)
os.environ.pop("CFA_AGENT_ENABLED", None)

from fastapi.testclient import TestClient  # noqa: E402

from cfa.api import app  # noqa: E402
from helpers import SMALL_TAPE  # noqa: E402

client = TestClient(app)
SAMPLE = {"agreement_sample": "agreement_plain.txt", "tape_sample": "consumer_loan_tape_2026-11-30.csv",
          "as_of": "2026-11-30"}


@pytest.fixture(scope="module")
def run_id():
    r = client.post("/api/runs", data={**SAMPLE, "extractor": "rules"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["missing"] == [] and body["report"]["borrowing_base"] > 0
    return body["id"]


def test_samples_listed():
    s = client.get("/api/samples").json()
    assert "agreement_hard.txt" in s["agreements"] and s["tapes"]


def test_sample_path_traversal_blocked():
    r = client.get("/api/samples/..%2Fpyproject.toml")
    assert r.status_code == 404 and "[project]" not in r.text
    assert client.get("/api/samples/..%2F..%2Fpyproject.toml").status_code == 404


def test_get_and_list(run_id):
    assert client.get(f"/api/runs/{run_id}").json()["id"] == run_id
    assert any(r["id"] == run_id for r in client.get("/api/runs").json())
    assert client.get("/api/runs/nope").status_code == 404


def test_review_override_recomputes(run_id):
    before = client.get(f"/api/runs/{run_id}").json()["report"]["borrowing_base"]
    r = client.post(f"/api/runs/{run_id}/review", json={"overrides": {"advance_rate": 0.5}})
    assert r.status_code == 200
    body = r.json()
    ar = next(t for t in body["terms"] if t["field"] == "advance_rate")
    assert ar["source"] == "human" and ar["value"] == 0.5
    assert body["report"]["borrowing_base"] < before
    bad = client.post(f"/api/runs/{run_id}/review", json={"overrides": {"advance_rate": 85}})
    assert bad.status_code == 400


def test_loans_csv(run_id):
    r = client.get(f"/api/runs/{run_id}/loans.csv")
    assert r.status_code == 200 and r.text.startswith("loan_id,")
    assert len(r.text.splitlines()) == 3001


def test_upload_files():
    files = {"agreement": ("a.txt", client.get("/api/samples/agreement_formal.txt").text, "text/plain"),
             "tape": ("t.csv", SMALL_TAPE, "text/csv")}
    r = client.post("/api/runs", data={"extractor": "rules", "as_of": "2026-01-01"}, files=files)
    assert r.status_code == 200 and r.json()["report"]["counts"]["loans"] == 7


def test_bad_tape_is_a_400():
    files = {"tape": ("t.csv", "a,b\n1,2\n", "text/csv")}
    r = client.post("/api/runs", data={"agreement_sample": "agreement_plain.txt"}, files=files)
    assert r.status_code == 400 and "missing columns" in r.json()["detail"]


def test_agent_needs_a_key():
    r = client.post("/api/runs", data={**SAMPLE, "extractor": "agent"})
    assert r.status_code == 400 and "ANTHROPIC_API_KEY" in r.json()["detail"]
