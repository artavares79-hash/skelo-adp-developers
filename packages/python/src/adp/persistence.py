"""Optional DURABLE replay / consumption state for the ADP reference implementation (SQLite, standard library only).

The default `SettlementEngine` keeps nonce history and "already released" markers in memory (ADP-v0.1.2 section 5.6 allows that but requires the state to
survive restarts for as long as a replayed object could still be accepted). `PersistentSettlementEngine` is a drop-in subclass with the SAME decisions and
the SAME exceptions; only the state lives in a database file that several processes may share.

Guarantees (all tested, see tests/test_persistence.py):
  * nonce uniqueness per (dealId, verifierId): exactly one registration wins, also across concurrent processes and across restarts;
  * one-time consumption per (dealId, acceptanceSpecHash): `claim_release` is an atomic INSERT - exactly one claimant wins;
  * crash safety: a claim survives a crash (WAL, synchronous=FULL). A deal that was claimed but whose release was never confirmed stays IN DOUBT and is
    REFUSED for everybody (never released twice) until an operator calls `abandon_release` (the release really did not happen) or `complete_release`;
  * the in-memory engine and its behaviour are untouched.

Two-phase protocol for a release that has side effects:
    engine.evaluate(...)                      -> ALLOWED (nonce is registered durably)
    engine.claim_release(deal_id, spec_hash)  -> True for exactly one caller (raises AlreadySettled for the others)   <- do this BEFORE the side effect
    ... perform the real release ...
    engine.complete_release(deal_id, spec_hash, "SETTLED")
The old call `engine.mark_consumed(deal_id, spec_hash)` still works: it claims (if not yet claimed) and completes in one step.
"""
from __future__ import annotations

import os
import sqlite3
import threading
import time

from .errors import AlreadySettled
from .settlement import SettlementEngine

SCHEMA_VERSION = "1"
_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS nonces (
    deal_id TEXT NOT NULL, verifier_id TEXT NOT NULL, nonce TEXT NOT NULL, seen_at REAL NOT NULL,
    PRIMARY KEY (deal_id, verifier_id, nonce)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS releases (
    deal_id TEXT NOT NULL, spec_hash TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('claimed', 'completed', 'abandoned')),
    claimant TEXT NOT NULL, claimed_at REAL NOT NULL, finished_at REAL, outcome TEXT, note TEXT,
    PRIMARY KEY (deal_id, spec_hash)
) WITHOUT ROWID;
"""


class DurableState:
    """A SQLite file shared by any number of threads/processes (WAL mode). One connection per thread; every operation is a single atomic statement."""

    def __init__(self, path, busy_timeout_seconds: float = 30.0):
        self.path = str(path)
        self.busy_timeout_seconds = busy_timeout_seconds
        self._local = threading.local()
        db = self._db()
        db.executescript(_SCHEMA)
        db.execute("INSERT OR IGNORE INTO meta VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
        found = db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0]
        if found != SCHEMA_VERSION:
            raise RuntimeError(f"unsupported state schema version {found!r} (this library knows {SCHEMA_VERSION!r})")

    def _db(self) -> sqlite3.Connection:
        db = getattr(self._local, "db", None)
        if db is None or getattr(self._local, "pid", None) != os.getpid():     # never reuse a connection across fork()
            db = sqlite3.connect(self.path, timeout=self.busy_timeout_seconds, isolation_level=None)
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA foreign_keys=ON")
            self._local.db, self._local.pid = db, os.getpid()
        return db

    def close(self):
        db = getattr(self._local, "db", None)
        if db is not None:
            db.close()
            self._local.db = None

    # ---- nonces -------------------------------------------------------------------------------------------------------------------------
    def register_nonce(self, deal_id: str, verifier_id: str, nonce: str) -> bool:
        """True if this call registered the nonce (first time ever), False if it was already known."""
        cur = self._db().execute("INSERT OR IGNORE INTO nonces VALUES (?,?,?,?)", (deal_id, verifier_id, nonce, time.time()))
        return cur.rowcount == 1

    def forget_nonce(self, deal_id: str, verifier_id: str, nonce: str) -> None:
        self._db().execute("DELETE FROM nonces WHERE deal_id=? AND verifier_id=? AND nonce=?", (deal_id, verifier_id, nonce))

    def nonce_known(self, deal_id: str, verifier_id: str, nonce: str) -> bool:
        return self._db().execute("SELECT 1 FROM nonces WHERE deal_id=? AND verifier_id=? AND nonce=?", (deal_id, verifier_id, nonce)).fetchone() is not None

    def release_state(self, deal_id: str, spec_hash: str):
        row = self._db().execute("SELECT state FROM releases WHERE deal_id=? AND spec_hash=?", (deal_id, spec_hash)).fetchone()
        return None if row is None or row[0] == "abandoned" else row[0]

    # ---- one-time consumption -----------------------------------------------------------------------------------------------------------
    def claim_release(self, deal_id: str, spec_hash: str, claimant: str = "") -> bool:
        """Atomically claim the one-time release. True for exactly one caller; False if claimed/completed before. An `abandoned` claim may be taken again."""
        db = self._db()
        claimant = claimant or f"pid:{os.getpid()}"
        if db.execute("INSERT OR IGNORE INTO releases VALUES (?,?, 'claimed', ?, ?, NULL, NULL, NULL)", (deal_id, spec_hash, claimant, time.time())).rowcount == 1:
            return True
        return db.execute("UPDATE releases SET state='claimed', claimant=?, claimed_at=?, finished_at=NULL, outcome=NULL WHERE deal_id=? AND spec_hash=? AND state='abandoned'",
                          (claimant, time.time(), deal_id, spec_hash)).rowcount == 1

    def complete_release(self, deal_id: str, spec_hash: str, outcome: str = "SETTLED") -> bool:
        return self._db().execute("UPDATE releases SET state='completed', finished_at=?, outcome=? WHERE deal_id=? AND spec_hash=? AND state='claimed'",
                                  (time.time(), outcome, deal_id, spec_hash)).rowcount == 1

    def abandon_release(self, deal_id: str, spec_hash: str, note: str = "") -> bool:
        """Operator decision: the claimed release did NOT happen. Only then may somebody claim it again."""
        return self._db().execute("UPDATE releases SET state='abandoned', finished_at=?, note=? WHERE deal_id=? AND spec_hash=? AND state='claimed'",
                                  (time.time(), note, deal_id, spec_hash)).rowcount == 1

    def is_consumed(self, deal_id: str, spec_hash: str) -> bool:
        row = self._db().execute("SELECT state FROM releases WHERE deal_id=? AND spec_hash=?", (deal_id, spec_hash)).fetchone()
        return row is not None and row[0] in ("claimed", "completed")

    def in_doubt(self) -> list[dict]:
        """Claims that were never completed or abandoned (for example because a process crashed mid-release)."""
        rows = self._db().execute("SELECT deal_id, spec_hash, claimant, claimed_at FROM releases WHERE state='claimed' ORDER BY claimed_at").fetchall()
        return [dict(zip(("deal_id", "spec_hash", "claimant", "claimed_at"), r)) for r in rows]

    def integrity_ok(self) -> bool:
        return self._db().execute("PRAGMA integrity_check").fetchone()[0] == "ok"


class PersistentSettlementEngine(SettlementEngine):
    """Drop-in replacement for SettlementEngine with durable, multi-process-safe nonce and consumption state."""

    def __init__(self, state: DurableState | str | os.PathLike, **engine_options):
        super().__init__(**engine_options)
        self.state = state if isinstance(state, DurableState) else DurableState(state)

    # -- same contract as the in-memory engine -------------------------------------------------------------------------------------------
    def check_and_register_nonce(self, vr: dict) -> None:
        if not self.state.register_nonce(vr["dealId"], vr["verifierId"], vr["nonce"]):
            raise ValueError(
                f"replay detected: (dealId, verifierId, nonce)={(vr['dealId'], vr['verifierId'], vr['nonce'])} already seen — "
                "ADP-v0.1.md §4.6 requires this VerificationResult to be discarded")

    def forget_nonce(self, vr: dict) -> None:
        self.state.forget_nonce(vr["dealId"], vr["verifierId"], vr["nonce"])

    def nonce_seen(self, vr: dict) -> bool:
        return self.state.nonce_known(vr["dealId"], vr["verifierId"], vr["nonce"])

    def release_state(self, deal_id: str, acceptance_spec_hash: str):
        return self.state.release_state(deal_id, acceptance_spec_hash)

    def is_consumed(self, deal_id: str, acceptance_spec_hash: str) -> bool:
        return self.state.is_consumed(deal_id, acceptance_spec_hash)

    def mark_consumed(self, deal_id: str, acceptance_spec_hash: str) -> None:
        """Compatible one-step form: claim (if nobody did) and complete. For releases with side effects prefer claim_release / complete_release."""
        self.state.claim_release(deal_id, acceptance_spec_hash)
        self.state.complete_release(deal_id, acceptance_spec_hash)

    # -- the safe two-phase API --------------------------------------------------------------------------------------------------------
    def claim_release(self, deal_id: str, acceptance_spec_hash: str, claimant: str = "") -> bool:
        """Atomic. Returns True for exactly one caller; everybody else gets AlreadySettled (also while the winner is still releasing, or died doing so)."""
        if not self.state.claim_release(deal_id, acceptance_spec_hash, claimant):
            raise AlreadySettled(f"(dealId, acceptanceSpecHash)=({deal_id}, {acceptance_spec_hash}) already claimed or settled — §5.6")
        return True

    def complete_release(self, deal_id: str, acceptance_spec_hash: str, outcome: str = "SETTLED") -> None:
        if not self.state.complete_release(deal_id, acceptance_spec_hash, outcome):
            raise RuntimeError("no claimed release to complete for this deal")

    def abandon_release(self, deal_id: str, acceptance_spec_hash: str, note: str = "") -> bool:
        return self.state.abandon_release(deal_id, acceptance_spec_hash, note)
