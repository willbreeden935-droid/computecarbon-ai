"""Task execution records (benchmark rows and live routed runs).

Local SQLite by default (computecarbon_runs.db). When SUPABASE_URL and SUPABASE_SERVICE_KEY
are set, each record is also inserted into the Supabase `runs` table through its REST API
(schema: db/migrations/002_runs.sql). Prompt text is never stored: only a SHA-256 hash of it.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sqlite3
import uuid

FIELDS = ["id", "created_at", "source", "task_hash", "category", "complexity", "model", "attempt", "escalated_from",
          "input_tokens", "output_tokens", "reasoning_tokens", "latency_s", "cost_usd", "cost_label", "kwh", "kwh_label",
          "verified", "verifier_reason", "graded_ok", "user_feedback", "simulated", "error"]


def task_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode()).hexdigest()


class RunStore:
    def __init__(self, path: str = "computecarbon_runs.db"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        cols = ", ".join(f"{f} {'text primary key' if f == 'id' else ''}" for f in FIELDS)
        self.db.execute(f"create table if not exists runs ({cols})")
        self.db.commit()
        self.supabase = (os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SERVICE_KEY"))

    def add(self, **rec) -> dict:
        rec = {"id": str(uuid.uuid4()), "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), **rec}
        if "prompt" in rec:  # never store text
            rec["task_hash"] = task_hash(rec.pop("prompt"))
        row = {f: rec.get(f) for f in FIELDS}
        self.db.execute(f"insert into runs values ({','.join('?' * len(FIELDS))})", [row[f] for f in FIELDS])
        self.db.commit()
        url, key = self.supabase
        if url and key:
            try:
                import httpx
                httpx.post(f"{url.rstrip('/')}/rest/v1/runs", json=row, timeout=10,
                           headers={"apikey": key, "Authorization": f"Bearer {key}", "Prefer": "return=minimal"})
            except Exception as e:  # pragma: no cover - remote store is best effort; local copy is authoritative
                row["error"] = f"supabase: {type(e).__name__}"
        return row

    def feedback(self, run_id: str, ok: bool) -> dict | None:
        self.db.execute("update runs set user_feedback=? where id=?", (int(ok), run_id))
        self.db.commit()
        cur = self.db.execute(f"select {','.join(FIELDS)} from runs where id=?", (run_id,))
        r = cur.fetchone()
        return dict(zip(FIELDS, r)) if r else None

    def all(self) -> list[dict]:
        return [dict(zip(FIELDS, r)) for r in self.db.execute(f"select {','.join(FIELDS)} from runs order by created_at")]

    def outcomes(self) -> list[dict]:
        """Rows with a known outcome (graded or user feedback) for the learner."""
        out = []
        for r in self.all():
            ok = r["graded_ok"] if r["graded_ok"] is not None else r["user_feedback"]
            if ok is not None and not r["simulated"]:
                out.append({"model": r["model"], "category": r["category"], "complexity": r["complexity"], "ok": bool(ok)})
        return out

    def export_json(self) -> str:
        return json.dumps(self.all(), indent=1)
