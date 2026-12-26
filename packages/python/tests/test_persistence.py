"""Durable replay / consumption state: restarts, concurrent processes, crash recovery, and compatibility with the in-memory engine."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import pytest

from adp import models, settlement
from adp.errors import AlreadySettled
from adp.persistence import SCHEMA_VERSION, DurableState, PersistentSettlementEngine

HERE = Path(__file__).resolve().parent
WORKER = HERE / "_persist_worker.py"
DEAL, SPEC = "3c1f6a52-7d0e-4b8a-9a52-6f2f0b1d7e33", "ab" * 32


@pytest.fixture
def db(tmp_path):
    return str(tmp_path / "state.sqlite3")


def run_workers(db, mode, count, extra=lambda i: [], timeout=120):
    """Starts `count` real processes, releases them through a barrier file at the same instant, and returns their parsed outputs."""
    barrier = os.path.join(os.path.dirname(db), f"go-{mode}-{time.time_ns()}")
    procs = [subprocess.Popen([sys.executable, "-B", str(WORKER), mode, db, barrier] + [str(x) for x in extra(i)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
             for i in range(count)]
    deadline = time.time() + 90
    while len([f for f in os.listdir(os.path.dirname(barrier)) if f.startswith(os.path.basename(barrier) + '.ready.')]) < count and time.time() < deadline:
        time.sleep(0.05)                                       # wait until EVERY process is imported, connected and waiting
    assert time.time() < deadline, 'workers did not become ready'
    Path(barrier).write_text("go")
    outputs = []
    for p in procs:
        out, err = p.communicate(timeout=timeout)
        assert p.returncode == 0, err[-500:]
        outputs.append(json.loads(out.strip().splitlines()[-1]))
    return outputs


def test_state_survives_a_restart(db):
    first = DurableState(db)
    assert first.register_nonce(DEAL, "v", "n-1") is True
    assert first.claim_release(DEAL, SPEC) is True
    first.close()
    second = DurableState(db)                                   # "restart": a brand-new object on the same file
    assert second.register_nonce(DEAL, "v", "n-1") is False
    assert second.claim_release(DEAL, SPEC) is False
    assert second.is_consumed(DEAL, SPEC) is True


def test_a_nonce_race_between_many_processes_has_exactly_one_winner(db):
    DurableState(db).close()
    results = run_workers(db, "nonce", 12)
    assert results.count(True) == 1 and results.count(False) == 11


def test_a_release_claim_race_between_many_processes_has_exactly_one_winner(db):
    DurableState(db).close()
    results = run_workers(db, "claim", 12)
    assert results.count(True) == 1 and results.count(False) == 11
    assert len(DurableState(db).in_doubt()) == 1                # claimed, never completed: visible to the operator


def test_many_overlapping_deals_never_produce_a_double_claim(db):
    DurableState(db).close()
    deals, workers = 40, 6
    won = run_workers(db, "many", workers, extra=lambda i: [i, deals])
    flat = [d for w in won for d in w]
    assert sorted(flat) == list(range(deals)), "every deal must be claimed by exactly one worker"
    assert DurableState(db).integrity_ok()


def test_crash_after_claim_leaves_the_deal_in_doubt_and_refused_until_an_operator_decides(db):
    DurableState(db).close()
    barrier = "-"
    crashed = subprocess.run([sys.executable, "-B", str(WORKER), "claim_then_crash", db, barrier], capture_output=True, text=True)
    assert crashed.returncode == 137                            # the worker really died
    after = DurableState(db)                                    # restart
    assert after.is_consumed(DEAL, SPEC) is True
    assert after.claim_release(DEAL, SPEC) is False             # nobody may release a second time ...
    doubt = after.in_doubt()
    assert [d["claimant"] for d in doubt] == ["crashing-worker"]   # ... and the operator can see who died
    assert after.abandon_release(DEAL, SPEC, "release confirmed NOT executed") is True
    assert after.claim_release(DEAL, SPEC) is True              # only after the explicit decision may it be retried
    assert after.complete_release(DEAL, SPEC) is True
    assert after.in_doubt() == [] and after.claim_release(DEAL, SPEC) is False


def test_a_nonce_registered_before_a_crash_is_still_known_afterwards(db):
    DurableState(db).close()
    assert subprocess.run([sys.executable, "-B", str(WORKER), "nonce_then_crash", db, "-"], capture_output=True).returncode == 137
    assert DurableState(db).register_nonce(DEAL, "verifier-1", "n-crash") is False


def test_complete_and_abandon_only_apply_to_a_claim(db):
    state = DurableState(db)
    assert state.complete_release(DEAL, SPEC) is False and state.abandon_release(DEAL, SPEC) is False
    assert state.claim_release(DEAL, SPEC) and state.complete_release(DEAL, SPEC, "SETTLED")
    assert state.abandon_release(DEAL, SPEC) is False           # a completed release can never be abandoned
    assert state.claim_release(DEAL, SPEC) is False


def test_end_to_end_eight_processes_release_the_same_deal_exactly_once(db):
    DurableState(db).close()
    results = run_workers(db, "release", 8, extra=lambda i: [i])
    kinds = [r["result"] for r in results]
    assert kinds.count("RELEASED") == 1, kinds
    assert set(kinds) <= {"RELEASED", "ALREADY_SETTLED"}, kinds
    state = DurableState(db)
    spec_hash = state._db().execute("SELECT spec_hash FROM releases").fetchone()[0]
    assert state.in_doubt() == [] and state.is_consumed(DEAL, spec_hash) is True


def _fixture(nonce):
    from adp.canonical import canonicalize, sha256_hex
    from adp.crypto import Keypair
    issuer, verifier, provider = (Keypair.from_seed("agent:issuer", bytes([1]) * 32), Keypair.from_seed("did:key:verifier", bytes([2]) * 32), Keypair.from_seed("agent:provider", bytes([3]) * 32))
    delivery_hash = sha256_hex(canonicalize({"claims": 3}))
    spec = models.sign_provider_ack(models.sign_acceptance_spec(models.build_acceptance_spec(
        deal_id=DEAL, subject_hash=sha256_hex(b"s"), verification_method={"type": "hash-equals", "algorithm": "sha-256", "canonicalization": "JCS-RFC8785"},
        acceptance_condition={"expectedHash": delivery_hash}, verifier_authorization={"mode": "designated-key", "verifierKeyId": verifier.kid, "verifierPubKey": verifier.public_key_b64u},
        not_before="2026-10-29T09:00:00Z", not_after="2026-10-29T10:00:00Z", evidence_requirements=["delivery-hash"], issuer=issuer.kid), issuer), provider)
    vr = models.sign_verification_result(models.build_verification_result(
        deal_id=DEAL, acceptance_spec_hash=models.acceptance_spec_hash(spec), delivery_hash=delivery_hash, verifier_id=verifier.kid, result="PASS",
        evidence_refs=[{"type": "delivery-hash", "hash": delivery_hash}], timestamp="2026-10-29T09:30:00Z", nonce=nonce), verifier)
    return spec, vr, issuer.public_key_b64u, provider.public_key_b64u, delivery_hash


def _sequence(engine):
    """Replay of the full life cycle against an engine; returns a list of outcomes."""
    out = []
    spec, vr, issuer_pub, provider_pub, dh = _fixture("n-1")
    spec_hash = models.acceptance_spec_hash(spec)
    call = lambda v: engine.evaluate(spec=spec, issuer_pubkey_b64u=issuer_pub, vr=v, bound_acceptance_spec_hash=spec_hash, actual_delivery_hash=dh, require_provider_ack=provider_pub)
    out.append(call(vr).decision.value)
    try:
        call(vr)
    except Exception as exc:
        out.append(type(exc).__name__)
    engine.mark_consumed(DEAL, spec_hash)
    try:
        call(_fixture("n-2")[1])
    except Exception as exc:
        out.append(type(exc).__name__)
    return out


def test_same_decisions_and_exception_types_as_the_in_memory_engine(db):
    memory = _sequence(settlement.SettlementEngine())
    durable = _sequence(PersistentSettlementEngine(db))
    assert memory == durable == ["ALLOWED", "ValueError", "AlreadySettled"]


def test_the_in_memory_engine_is_unchanged_and_needs_no_database():
    engine = settlement.SettlementEngine()
    assert not hasattr(engine, "state")
    assert _sequence(engine) == ["ALLOWED", "ValueError", "AlreadySettled"]


def test_wal_mode_full_sync_and_integrity(db):
    state = DurableState(db)
    conn = state._db()
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA synchronous").fetchone()[0] == 2        # FULL
    assert state.integrity_ok()


def test_unknown_schema_versions_are_refused_not_guessed(db):
    state = DurableState(db)
    state._db().execute("UPDATE meta SET value='99' WHERE key='schema_version'")
    with pytest.raises(RuntimeError, match="unsupported state schema"):
        DurableState(db)


def test_a_connection_is_never_shared_across_threads(db):
    import threading
    state = DurableState(db)
    results = []
    threads = [threading.Thread(target=lambda i=i: results.append(state.register_nonce(DEAL, "v", f"t-{i % 4}"))) for i in range(40)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count(True) == 4 and results.count(False) == 36
