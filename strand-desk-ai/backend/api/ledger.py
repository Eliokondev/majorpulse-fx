"""Append-only, SHA-256 hash-chained ledger in SQLite.

Every record stores `prev_hash` and
    record_hash = sha256(canonical_json(seq, ts, kind, ref, payload) + prev_hash)
SQLite triggers reject UPDATE and DELETE, so the only way to alter history is to bypass the
database's own rules, and `verify_chain()` then reports the first broken record.

Signals are never edited in place: an opening record and a later resolution record are both
appended, and the current state of a signal is the fold of its records.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path

from backend.config import LEDGER_PATH

GENESIS = "0" * 64
SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger (
    seq INTEGER PRIMARY KEY,
    ts INTEGER NOT NULL,
    kind TEXT NOT NULL,
    ref TEXT,
    payload TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    record_hash TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS ledger_kind ON ledger(kind);
CREATE INDEX IF NOT EXISTS ledger_ref ON ledger(ref);
CREATE TRIGGER IF NOT EXISTS ledger_no_update BEFORE UPDATE ON ledger
BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
CREATE TRIGGER IF NOT EXISTS ledger_no_delete BEFORE DELETE ON ledger
BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
"""

SIGNAL_OPENED = "SIGNAL_OPENED"
SIGNAL_RESOLVED = "SIGNAL_RESOLVED"
SCAN = "SCAN"
BRIEFING = "BRIEFING"
ADMIN = "ADMIN_ACTION"
AUDIT = "AUDIT_ATTACHED"


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def compute_hash(seq: int, ts: int, kind: str, ref: str | None, payload_json: str, prev_hash: str) -> str:
    body = canonical({"seq": seq, "ts": ts, "kind": kind, "ref": ref, "payload": json.loads(payload_json)})
    return hashlib.sha256((body + prev_hash).encode("utf-8")).hexdigest()


class Ledger:
    def __init__(self, path: Path | str = LEDGER_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._con = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None)
        self._con.execute("PRAGMA journal_mode=WAL")
        self._con.executescript(SCHEMA)

    def close(self) -> None:
        self._con.close()

    def append(self, kind: str, payload: dict, ref: str | None = None, ts: int | None = None) -> dict:
        ts = int(ts if ts is not None else time.time() * 1000)
        payload_json = canonical(payload)
        with self._lock:
            self._con.execute("BEGIN IMMEDIATE")
            try:
                row = self._con.execute("SELECT seq, record_hash FROM ledger ORDER BY seq DESC LIMIT 1").fetchone()
                seq = (row[0] + 1) if row else 1
                prev = row[1] if row else GENESIS
                h = compute_hash(seq, ts, kind, ref, payload_json, prev)
                self._con.execute("INSERT INTO ledger (seq, ts, kind, ref, payload, prev_hash, record_hash) VALUES (?,?,?,?,?,?,?)",
                                  (seq, ts, kind, ref, payload_json, prev, h))
                self._con.execute("COMMIT")
            except Exception:
                self._con.execute("ROLLBACK")
                raise
        return {"seq": seq, "ts": ts, "kind": kind, "ref": ref, "payload": payload, "prev_hash": prev, "record_hash": h}

    def records(self, kind: str | None = None, ref: str | None = None, limit: int | None = None,
                newest_first: bool = False) -> list[dict]:
        sql = "SELECT seq, ts, kind, ref, payload, prev_hash, record_hash FROM ledger"
        cond, params = [], []
        if kind:
            cond.append("kind = ?"); params.append(kind)
        if ref:
            cond.append("ref = ?"); params.append(ref)
        if cond:
            sql += " WHERE " + " AND ".join(cond)
        sql += " ORDER BY seq " + ("DESC" if newest_first else "ASC")
        if limit:
            sql += " LIMIT ?"; params.append(limit)
        with self._lock:
            rows = self._con.execute(sql, params).fetchall()
        return [{"seq": r[0], "ts": r[1], "kind": r[2], "ref": r[3], "payload": json.loads(r[4]),
                 "prev_hash": r[5], "record_hash": r[6]} for r in rows]

    def head(self) -> dict | None:
        recs = self.records(limit=1, newest_first=True)
        return recs[0] if recs else None

    def count(self) -> int:
        with self._lock:
            return int(self._con.execute("SELECT count(*) FROM ledger").fetchone()[0])

    def verify_chain(self) -> dict:
        t0 = time.time()
        with self._lock:
            rows = self._con.execute("SELECT seq, ts, kind, ref, payload, prev_hash, record_hash FROM ledger ORDER BY seq").fetchall()
        prev = GENESIS
        expected_seq = 1
        for seq, ts, kind, ref, payload, prev_hash, rec_hash in rows:
            problem = None
            if seq != expected_seq:
                problem = f"sequence gap: expected {expected_seq}, found {seq}"
            elif prev_hash != prev:
                problem = "prev_hash does not match the previous record"
            elif compute_hash(seq, ts, kind, ref, payload, prev_hash) != rec_hash:
                problem = "record_hash does not match its contents"
            if problem:
                return {"ok": False, "length": len(rows), "first_bad_seq": seq, "problem": problem,
                        "head_hash": rows[-1][6] if rows else GENESIS, "checked_ms": int((time.time() - t0) * 1000)}
            prev = rec_hash
            expected_seq += 1
        return {"ok": True, "length": len(rows), "first_bad_seq": None, "problem": None,
                "head_hash": prev, "checked_ms": int((time.time() - t0) * 1000)}

    # ------------------------------------------------------------ signal views
    def signal_states(self) -> dict[str, dict]:
        """Fold SIGNAL_OPENED and SIGNAL_RESOLVED records into the current state per signal."""
        out: dict[str, dict] = {}
        for rec in self.records():
            if rec["kind"] == SIGNAL_OPENED:
                sig = dict(rec["payload"])
                sig.update(state="ACTIVE", opened_seq=rec["seq"], opened_hash=rec["record_hash"])
                out[rec["ref"]] = sig
            elif rec["kind"] == SIGNAL_RESOLVED and rec["ref"] in out:
                res = rec["payload"]
                out[rec["ref"]].update(state=res["state"], resolution=res, resolved_seq=rec["seq"],
                                       resolved_hash=rec["record_hash"])
        return out

    def active_signals(self) -> list[dict]:
        return [s for s in self.signal_states().values() if s["state"] == "ACTIVE"]
