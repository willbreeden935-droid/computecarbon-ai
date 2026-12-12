"""Task-level observability: every business task gets one ID, and every model
call, retry, tool call and retrieval is attached to it.

Privacy by default:
* Prompts and outputs are NOT stored. Only a salted SHA-256 fingerprint is kept
  if you opt in (store_fingerprint=True), so duplicates can be detected.
* Retention: purge_older_than(days) deletes old rows.
* Storage: a local SQLite file you control. An OpenTelemetry exporter is
  available via `to_otel_attributes()` using GenAI semantic-convention keys.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from .estimator import estimate_call

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks(
  task_id TEXT PRIMARY KEY, task_type TEXT, started REAL, finished REAL,
  succeeded INTEGER, quality_score REAL, region TEXT, meta TEXT);
CREATE TABLE IF NOT EXISTS calls(
  call_id TEXT PRIMARY KEY, task_id TEXT, ts REAL, kind TEXT, model_id TEXT,
  input_tokens INTEGER, output_tokens INTEGER, reasoning_tokens INTEGER,
  seconds REAL, is_retry INTEGER, cached INTEGER, cost_usd REAL,
  kwh_low REAL, kwh_high REAL, kg_low REAL, kg_high REAL,
  energy_status TEXT, measured_kwh REAL, fingerprint TEXT);
"""


class Tracker:
    def __init__(self, path: str | os.PathLike = "computecarbon.db", store_fingerprint: bool = False,
                 salt: str | None = None):
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.store_fingerprint = store_fingerprint
        self.salt = salt or os.environ.get("CC_SALT", "change-me")

    def _fp(self, text: str | None) -> str | None:
        if not (self.store_fingerprint and text):
            return None
        return hashlib.sha256((self.salt + text).encode()).hexdigest()

    @contextmanager
    def task(self, task_type: str, region: str | None = None, **meta):
        tid = str(uuid.uuid4())
        self.db.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?)",
                        (tid, task_type, time.time(), None, None, None, region, json.dumps(meta)))
        handle = _TaskHandle(self, tid)
        try:
            yield handle
        finally:
            self.db.execute("UPDATE tasks SET finished=?, succeeded=?, quality_score=? WHERE task_id=?",
                            (time.time(), handle.succeeded, handle.quality, tid))
            self.db.commit()

    def record_call(self, task_id: str, model_id: str | None, input_tokens: int = 0, output_tokens: int = 0,
                    seconds: float | None = None, kind: str = "llm", is_retry: bool = False, cached: bool = False,
                    reasoning_tokens: int = 0, measured_kwh: float | None = None, prompt: str | None = None,
                    cost_usd: float | None = None) -> str:
        cid = str(uuid.uuid4())
        kwh = kg = (None, None)
        status, cost = "unavailable", cost_usd or 0.0
        if kind == "llm" and model_id and not cached:
            e = estimate_call(model_id, input_tokens, output_tokens + reasoning_tokens)
            kwh, kg = (e.energy_kwh.low, e.energy_kwh.high), (e.usage_kgco2e.low, e.usage_kgco2e.high)
            status = "measured" if measured_kwh is not None else e.energy_status
            cost = cost_usd if cost_usd is not None else e.cost_usd
        self.db.execute("INSERT INTO calls VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (cid, task_id, time.time(), kind, model_id, input_tokens, output_tokens, reasoning_tokens,
                         seconds, int(is_retry), int(cached), cost, *kwh, *kg, status, measured_kwh,
                         self._fp(prompt)))
        return cid

    def task_summary(self, task_id: str) -> dict:
        cur = self.db.execute(
            "SELECT COUNT(*), SUM(is_retry), SUM(kind='tool'), SUM(kind='retrieval'), SUM(cached),"
            " SUM(input_tokens), SUM(output_tokens), SUM(cost_usd), SUM(kwh_low), SUM(kwh_high),"
            " SUM(kg_low), SUM(kg_high), SUM(seconds) FROM calls WHERE task_id=?", (task_id,))
        r = cur.fetchone()
        t = self.db.execute("SELECT task_type, succeeded, quality_score FROM tasks WHERE task_id=?",
                            (task_id,)).fetchone()
        keys = ["calls", "retries", "tool_calls", "retrievals", "cached", "input_tokens", "output_tokens",
                "cost_usd", "kwh_low", "kwh_high", "kg_low", "kg_high", "seconds"]
        return {"task_id": task_id, "task_type": t[0], "succeeded": t[1], "quality": t[2],
                **{k: (v or 0) for k, v in zip(keys, r)}}

    def portfolio(self) -> dict:
        r = self.db.execute("SELECT COUNT(*), SUM(succeeded) FROM tasks").fetchone()
        c = self.db.execute("SELECT SUM(cost_usd), SUM((kwh_low+kwh_high)/2), SUM((kg_low+kg_high)/2) FROM calls"
                            ).fetchone()
        n, s = r[0] or 0, r[1] or 0
        return {"tasks": n, "successful": s, "cost_usd": c[0] or 0, "kwh": c[1] or 0, "kg_co2e": c[2] or 0,
                "cost_per_success": (c[0] or 0) / s if s else None}

    def purge_older_than(self, days: float) -> int:
        cutoff = time.time() - days * 86400
        old = [r[0] for r in self.db.execute("SELECT task_id FROM tasks WHERE started<?", (cutoff,))]
        self.db.executemany("DELETE FROM calls WHERE task_id=?", [(t,) for t in old])
        self.db.executemany("DELETE FROM tasks WHERE task_id=?", [(t,) for t in old])
        self.db.commit()
        return len(old)


class _TaskHandle:
    def __init__(self, tracker: Tracker, task_id: str):
        self.t, self.task_id = tracker, task_id
        self.succeeded: int | None = None
        self.quality: float | None = None

    def call(self, **kw) -> str:
        return self.t.record_call(self.task_id, **kw)

    def done(self, succeeded: bool, quality: float | None = None):
        self.succeeded, self.quality = int(succeeded), quality


def to_otel_attributes(call_row: dict) -> dict:
    """Map a call to OpenTelemetry GenAI semantic-convention attribute names."""
    return {
        "gen_ai.request.model": call_row.get("model_id"),
        "gen_ai.usage.input_tokens": call_row.get("input_tokens"),
        "gen_ai.usage.output_tokens": call_row.get("output_tokens"),
        "computecarbon.task_id": call_row.get("task_id"),
        "computecarbon.energy_kwh.low": call_row.get("kwh_low"),
        "computecarbon.energy_kwh.high": call_row.get("kwh_high"),
        "computecarbon.energy_status": call_row.get("energy_status"),
    }
