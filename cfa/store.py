"""SQLite store for runs, so a reviewer can come back to one and edit terms."""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone


class RunStore:
    def __init__(self, path: str = "runs.db"):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        with self.lock:
            self.conn.execute(
                """CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, created_at TEXT, agreement_name TEXT, tape_name TEXT,
                    extractor TEXT, agreement_text TEXT, tape_text TEXT, result TEXT)"""
            )
            self.conn.commit()

    def add(self, agreement_name: str, tape_name: str, extractor: str, agreement_text: str,
            tape_text: str, result: dict) -> str:
        run_id = uuid.uuid4().hex[:12]
        with self.lock:
            self.conn.execute(
                "INSERT INTO runs VALUES (?,?,?,?,?,?,?,?)",
                (run_id, datetime.now(timezone.utc).isoformat(timespec="seconds"), agreement_name,
                 tape_name, extractor, agreement_text, tape_text, json.dumps(result)),
            )
            self.conn.commit()
        return run_id

    def get(self, run_id: str) -> dict | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        keys = ["id", "created_at", "agreement_name", "tape_name", "extractor", "agreement_text",
                "tape_text", "result"]
        rec = dict(zip(keys, row))
        rec["result"] = json.loads(rec["result"])
        return rec

    def update_result(self, run_id: str, result: dict) -> None:
        with self.lock:
            self.conn.execute("UPDATE runs SET result = ? WHERE id = ?", (json.dumps(result), run_id))
            self.conn.commit()

    def list(self, limit: int = 50) -> list[dict]:
        with self.lock:
            rows = self.conn.execute(
                "SELECT id, created_at, agreement_name, tape_name, extractor, result FROM runs "
                "ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            res = json.loads(r[5])
            rep = res.get("report") or {}
            out.append({"id": r[0], "created_at": r[1], "agreement_name": r[2], "tape_name": r[3],
                        "extractor": r[4], "borrowing_base": rep.get("borrowing_base"),
                        "missing": res.get("missing", [])})
        return out
