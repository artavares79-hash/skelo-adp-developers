"""Hardening of the protocol core (audit 2026-12-23 findings F1-F4) plus adversarial tests. NOT subject to the legacy-date fixture: every
engine here runs under the secure defaults (wall-clock expiry, guarded SETTLED, proof-backed DealRecord)."""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

import pytest

from adp import dealrecord, models, settlement, state_machine
from adp.errors import (AlreadySettled, InvalidSignature, InvalidTimestamp, UnauthorizedVerifier, VerificationExpired)
from adp.persistence import PersistentSettlementEngine
from test_t3_payment_free import DEAL_ID, Deal3, S, _kp, sha256_hex

IN = datetime(2026, 10, 29, 9, 45, tzinfo=timezone.utc)          # inside the fixture window 09:00-10:00
LATE = datetime(2026, 10, 29, 10, 30, tzinfo=timezone.utc)       # after notAfter

insurer = pytest.fixture(lambda: _kp("agent:insurer.example", 1))
reviewer = pytest.fixture(lambda: _kp("did:key:claims-reviewer-1", 2))
provider = pytest.fixture(lambda: _kp("agent:review-agent.example", 3))


def kw(d, vr, dh, **extra):
    return dict(spec=d.spec, issuer_pubkey_b64u=d.insurer.public_key_b64u, vr=vr, bound_acceptance_spec_hash=d.spec_hash, actual_delivery_hash=dh, **extra)


def verified_deal():
    deal = state_machine.Deal(DEAL_ID)
    for s in (S.ACCEPTANCE_LOCKED, S.DELIVERED, S.VERIFIED_PASS):
        deal.transition(s)
    return deal


# ---- F1: expired deal must not release -----------------------------------------------------------------------------------------------
def test_f1_default_engine_refuses_after_not_after(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    with pytest.raises(VerificationExpired):
        settlement.SettlementEngine(clock=lambda: LATE).evaluate(**kw(d, vr, dh))


def test_f1_default_engine_uses_the_real_clock(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)      # fixture window is in the past today
    with pytest.raises(VerificationExpired):
        settlement.SettlementEngine().evaluate(**kw(d, vr, dh))


def test_f1_inside_window_is_allowed_and_boundary_is_inclusive(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    assert settlement.SettlementEngine(clock=lambda: IN).evaluate(**kw(d, vr, dh)).decision == settlement.SettlementDecision.ALLOWED
    edge = datetime(2026, 10, 29, 10, 0, tzinfo=timezone.utc)
    assert settlement.SettlementEngine(clock=lambda: edge).evaluate(**kw(d, vr, dh)).decision == settlement.SettlementDecision.ALLOWED
    with pytest.raises(VerificationExpired):
        settlement.SettlementEngine(clock=lambda: edge + timedelta(seconds=1)).evaluate(**kw(d, vr, dh))


def test_f1_result_timestamp_in_the_future_is_refused(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)       # verifier stamped 09:30
    early = datetime(2026, 10, 29, 9, 10, tzinfo=timezone.utc)
    with pytest.raises(InvalidTimestamp):
        settlement.SettlementEngine(clock=lambda: early).evaluate(**kw(d, vr, dh))


def test_f1_explicit_now_overrides_clock_and_must_be_aware(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    e = settlement.SettlementEngine(clock=lambda: LATE)
    assert e.evaluate(**kw(d, vr, dh, now=IN)).decision == settlement.SettlementDecision.ALLOWED
    with pytest.raises(InvalidTimestamp):
        settlement.SettlementEngine().evaluate(**kw(d, vr, dh, now=datetime(2026, 10, 29, 9, 45)))


def test_f1_legacy_policy_must_be_requested_by_name(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    e = settlement.SettlementEngine(expiry_policy="result-timestamp-only")
    assert e.evaluate(**kw(d, vr, dh)).decision == settlement.SettlementDecision.ALLOWED
    with pytest.raises(ValueError):
        settlement.SettlementEngine(expiry_policy="whenever")


# ---- F2: naive / malformed timestamps fail closed with a named error -------------------------------------------------------------------
@pytest.mark.parametrize("bad", ["2026-10-29T09:30:00", "2026-10-29 09:30:00", "yesterday", "", None, 12345])
def test_f2_bad_timestamp_in_result_is_a_named_error(insurer, reviewer, bad):
    d = Deal3(insurer, reviewer)
    unsigned = models.build_verification_result(deal_id=DEAL_ID, acceptance_spec_hash=d.spec_hash, delivery_hash=d.expected_hash, verifier_id=reviewer.kid,
                                                result="PASS", evidence_refs=[{"type": "delivery-hash", "hash": d.expected_hash}], timestamp=bad, nonce="n-bad-ts")
    try:
        vr = models.sign_verification_result(unsigned, reviewer)
    except Exception:
        return                                                                  # builder/signer may already refuse: also fail-closed
    with pytest.raises(InvalidTimestamp) as ei:
        settlement.SettlementEngine(clock=lambda: IN).evaluate(**kw(d, vr, d.expected_hash))
    assert ei.value.code == "VERIFICATION_EXPIRED" and not isinstance(ei.value, TypeError)


def test_f2_naive_timestamp_in_the_spec_window_is_refused(insurer, reviewer):
    d = Deal3(insurer, reviewer)
    with pytest.raises(InvalidTimestamp):
        models.check_within_validity({"validity": {"notBefore": "2026-10-29T09:00:00", "notAfter": "2026-10-29T10:00:00Z"}}, {"timestamp": "2026-10-29T09:30:00Z"})


def test_f2_offset_timestamps_compare_correctly(insurer, reviewer):
    # 11:30+02:00 is 09:30Z: inside the window; 09:30-05:00 is 14:30Z: outside it
    ok = {"validity": {"notBefore": "2026-10-29T09:00:00Z", "notAfter": "2026-10-29T10:00:00Z"}}
    models.check_within_validity(ok, {"timestamp": "2026-10-29T11:30:00+02:00"})
    with pytest.raises(VerificationExpired):
        models.check_within_validity(ok, {"timestamp": "2026-10-29T09:30:00-05:00"})


# ---- F3: a rejected or failed attempt must never burn state -----------------------------------------------------------------------------
def test_f3_expired_attempt_does_not_burn_the_nonce(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    e = settlement.SettlementEngine()
    with pytest.raises(VerificationExpired):
        e.evaluate(**kw(d, vr, dh, now=LATE))
    assert not e.nonce_seen(vr)
    assert e.evaluate(**kw(d, vr, dh, now=IN)).decision == settlement.SettlementDecision.ALLOWED     # the same, valid result still works


def test_f3_already_settled_attempt_does_not_burn_a_new_nonce(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    e = settlement.SettlementEngine(clock=lambda: IN); deal = verified_deal()
    e.settle(deal, **kw(d, vr, dh))
    vr2, _ = d.verification(d.expected_report, nonce="n-second")
    with pytest.raises(AlreadySettled):
        e.evaluate(**kw(d, vr2, dh))
    assert not e.nonce_seen(vr2)


def test_f3_settle_rolls_back_when_the_transition_fails(insurer, reviewer, monkeypatch):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    e = settlement.SettlementEngine(clock=lambda: IN); deal = verified_deal()
    monkeypatch.setattr(state_machine.Deal, "transition", lambda self, to, **k: (_ for _ in ()).throw(RuntimeError("simulated crash")))
    with pytest.raises(RuntimeError):
        e.settle(deal, **kw(d, vr, dh))
    assert not e.is_consumed(DEAL_ID, d.spec_hash) and not e.nonce_seen(vr) and deal.state == S.VERIFIED_PASS
    monkeypatch.undo()
    assert e.settle(deal, **kw(d, vr, dh)).decision == settlement.SettlementDecision.ALLOWED and deal.state == S.SETTLED


def test_f3_crash_after_claim_is_in_doubt_not_silently_open_or_double_released(insurer, reviewer, tmp_path):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    db = tmp_path / "state.sqlite3"
    e1 = PersistentSettlementEngine(db, clock=lambda: IN)
    e1.claim_release(DEAL_ID, d.spec_hash)                                      # the process dies right here (before any completion)
    e2 = PersistentSettlementEngine(db, clock=lambda: IN)                       # restart
    deal = verified_deal()
    assert e2.reconcile(deal, d.spec_hash) == "IN_DOUBT" and deal.state == S.VERIFIED_PASS
    with pytest.raises(AlreadySettled):
        e2.settle(deal, **kw(d, vr, dh))                                        # refused for everybody ...
    assert e2.abandon_release(DEAL_ID, d.spec_hash, "operator: release did not happen")
    assert e2.settle(deal, **kw(d, vr, dh)).decision == settlement.SettlementDecision.ALLOWED     # ... until an operator decides


def test_f3_reconcile_brings_a_lost_deal_forward_after_a_completed_release(insurer, reviewer, tmp_path):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    db = tmp_path / "state.sqlite3"
    PersistentSettlementEngine(db, clock=lambda: IN).settle(verified_deal(), **kw(d, vr, dh))
    lost = verified_deal()                                                      # restarted process: deal object back at VERIFIED_PASS
    e = PersistentSettlementEngine(db, clock=lambda: IN)
    assert e.reconcile(lost, d.spec_hash) == "SETTLED" and lost.state == S.SETTLED
    assert PersistentSettlementEngine(db).reconcile(state_machine.Deal("other-deal"), d.spec_hash) == "OPEN"


# ---- F4: SETTLED is only reachable through a valid settlement -------------------------------------------------------------------------
def test_f4_settled_cannot_be_requested_directly(insurer, reviewer):
    deal = verified_deal()
    with pytest.raises(state_machine.IllegalTransition):
        deal.transition(S.SETTLED)
    assert deal.state == S.VERIFIED_PASS


def test_f4_forged_or_foreign_or_unclaimed_results_do_not_open_settled(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    e = settlement.SettlementEngine(clock=lambda: IN)
    forged = settlement.SettlementResult(settlement.SettlementDecision.ALLOWED, "trust me", deal_id=DEAL_ID, spec_hash=d.spec_hash)
    with pytest.raises(state_machine.IllegalTransition):
        verified_deal().transition(S.SETTLED, settlement=forged)
    res = e.evaluate(**kw(d, vr, dh))                                           # genuine ALLOWED, but release NOT claimed yet
    with pytest.raises(state_machine.IllegalTransition):
        verified_deal().transition(S.SETTLED, settlement=res)
    e.mark_consumed(DEAL_ID, d.spec_hash)
    other = state_machine.Deal("some-other-deal")
    for s_ in (S.ACCEPTANCE_LOCKED, S.DELIVERED, S.VERIFIED_PASS): other.transition(s_)
    with pytest.raises(state_machine.IllegalTransition):
        other.transition(S.SETTLED, settlement=res)                             # result belongs to another deal
    ok = verified_deal(); ok.transition(S.SETTLED, settlement=res); assert ok.state == S.SETTLED


def test_f4_fail_and_denied_results_never_settle(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification({"reportVersion": "x"})        # a FAIL
    e = settlement.SettlementEngine(clock=lambda: IN); deal = verified_deal()
    res = e.settle(deal, **kw(d, vr, dh))
    assert res.decision == settlement.SettlementDecision.DENIED and deal.state == S.VERIFIED_PASS and not e.is_consumed(DEAL_ID, d.spec_hash)
    with pytest.raises(state_machine.IllegalTransition):
        deal.transition(S.SETTLED, settlement=res)


def test_f4_settle_requires_verified_pass_and_matching_deal(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    e = settlement.SettlementEngine(clock=lambda: IN)
    with pytest.raises(state_machine.IllegalTransition):
        e.settle(state_machine.Deal(DEAL_ID), **kw(d, vr, dh))                  # still CREATED
    wrong = state_machine.Deal("other"); [wrong.transition(s) for s in (S.ACCEPTANCE_LOCKED, S.DELIVERED, S.VERIFIED_PASS)]
    with pytest.raises(state_machine.IllegalTransition):
        e.settle(wrong, **kw(d, vr, dh))


def _record_inputs(d, vr, dh):
    return [{"type": "adp.acceptance_spec", "hash": d.spec_hash}, {"type": "adp.verification_result", "hash": models.verification_result_hash(vr)},
            {"type": "a2a.artifact", "hash": dh}, {"type": "adp.owner_authorization", "hash": sha256_hex(b"auth")}]


def test_f4_settled_record_needs_the_signed_pass_result(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report); entries = _record_inputs(d, vr, dh)
    rev = reviewer.public_key_b64u
    assert dealrecord.build_deal_record(deal_id=DEAL_ID, entries=entries, outcome="SETTLED", verification_result=vr, verifier_pubkey_b64u=rev)["outcome"] == "SETTLED"
    with pytest.raises(dealrecord.DealRecordError):                              # no proof at all
        dealrecord.build_deal_record(deal_id=DEAL_ID, entries=entries, outcome="SETTLED")
    fail_vr, _ = d.verification({"reportVersion": "x"})
    fe = [e if e["type"] != "adp.verification_result" else {"type": e["type"], "hash": models.verification_result_hash(fail_vr)} for e in entries]
    with pytest.raises(dealrecord.DealRecordError):                              # a FAIL result cannot back SETTLED
        dealrecord.build_deal_record(deal_id=DEAL_ID, entries=fe, outcome="SETTLED", verification_result=fail_vr, verifier_pubkey_b64u=rev)
    with pytest.raises(dealrecord.DealRecordError):                              # entry hash of some other object
        dealrecord.build_deal_record(deal_id=DEAL_ID, entries=[{**e, "hash": sha256_hex(b"x")} if e["type"] == "adp.verification_result" else e for e in entries],
                                     outcome="SETTLED", verification_result=vr, verifier_pubkey_b64u=rev)
    with pytest.raises(dealrecord.DealRecordError):                              # PASS signed by the wrong key
        dealrecord.build_deal_record(deal_id=DEAL_ID, entries=entries, outcome="SETTLED", verification_result=vr, verifier_pubkey_b64u=insurer.public_key_b64u)
    forged = dict(vr, result="PASS", nonce="tampered")                           # body changed after signing
    with pytest.raises(dealrecord.DealRecordError):
        dealrecord.build_deal_record(deal_id=DEAL_ID, entries=entries, outcome="SETTLED", verification_result=forged, verifier_pubkey_b64u=rev)
    with pytest.raises(dealrecord.DealRecordError):                              # result of another deal
        dealrecord.build_deal_record(deal_id="other-deal", entries=entries, outcome="SETTLED", verification_result=vr, verifier_pubkey_b64u=rev)
    assert dealrecord.build_deal_record(deal_id=DEAL_ID, entries=[e for e in entries if e["type"] != "adp.owner_authorization"] + [{"type": "ap2.open_mandate", "hash": sha256_hex(b"m")}],
                                        outcome="REJECTED")["outcome"] == "REJECTED"        # REJECTED needs no PASS proof
    with pytest.raises(ValueError):
        dealrecord.build_deal_record(deal_id=DEAL_ID, entries=entries, outcome="SETTLED", proof_policy="sure")


# ---- payment-free profile: providerAck is mandatory -------------------------------------------------------------------------------------
def test_profile_payment_free_requires_the_provider_key(insurer, reviewer, provider):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    spec = models.sign_provider_ack(d.spec, provider)
    e = settlement.SettlementEngine(clock=lambda: IN, profile="payment-free")
    with pytest.raises(InvalidSignature):
        e.evaluate(**kw(d, vr, dh))                                              # without a provider key the ack cannot be verified
    r = e.evaluate(spec=spec, issuer_pubkey_b64u=insurer.public_key_b64u, vr=vr, bound_acceptance_spec_hash=d.spec_hash, actual_delivery_hash=dh,
                   require_provider_ack=provider.public_key_b64u)
    assert r.decision == settlement.SettlementDecision.ALLOWED
    with pytest.raises(ValueError):
        settlement.SettlementEngine(profile="anything")


# ---- replay / concurrency / authorization / signatures ------------------------------------------------------------------------------------
@pytest.mark.parametrize("make", ["memory", "persistent"])
def test_concurrent_settlement_has_exactly_one_winner(insurer, reviewer, tmp_path, make):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    engine = settlement.SettlementEngine(clock=lambda: IN) if make == "memory" else PersistentSettlementEngine(tmp_path / "s.sqlite3", clock=lambda: IN)
    deals = [verified_deal() for _ in range(12)]                                 # twelve workers, each with its own view of the deal
    barrier, results = threading.Barrier(12), []

    def run(deal):
        barrier.wait()
        try:
            engine.settle(deal, **kw(d, vr, dh)); results.append("won")
        except AlreadySettled:
            results.append("settled")
        except ValueError:
            results.append("replay")

    ts = [threading.Thread(target=run, args=(x,)) for x in deals]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert results.count("won") == 1 and len(results) == 12
    assert sum(1 for x in deals if x.state == S.SETTLED) == 1


def test_replay_of_a_settled_result_is_refused_with_the_replay_error(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    e = settlement.SettlementEngine(clock=lambda: IN); e.settle(verified_deal(), **kw(d, vr, dh))
    with pytest.raises(ValueError, match="replay"):
        e.evaluate(**kw(d, vr, dh))


def test_unauthorized_verifier_and_forged_signature_stay_refused(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    e = settlement.SettlementEngine(clock=lambda: IN)
    other = _kp("did:key:someone-else", 9)
    bad = dict(vr, verifierId=other.kid)
    with pytest.raises(UnauthorizedVerifier):
        e.evaluate(**kw(d, bad, dh))
    with pytest.raises(InvalidSignature):
        e.evaluate(**kw(d, dict(vr, nonce="swapped-after-signing"), dh))
    tampered_spec = dict(d.spec, subjectHash="00" * 32)
    with pytest.raises(InvalidSignature):
        e.evaluate(**{**kw(d, vr, dh), "spec": tampered_spec})
    assert not e.nonce_seen(vr)


def test_timestamp_manipulation_cannot_extend_a_deal(insurer, reviewer):
    d = Deal3(insurer, reviewer)
    unsigned = models.build_verification_result(deal_id=DEAL_ID, acceptance_spec_hash=d.spec_hash, delivery_hash=d.expected_hash, verifier_id=reviewer.kid, result="PASS",
                                                evidence_refs=[{"type": "delivery-hash", "hash": d.expected_hash}], timestamp="2026-10-29T09:59:59Z", nonce="n-edge")
    vr = models.sign_verification_result(unsigned, reviewer)
    with pytest.raises(VerificationExpired):                                      # an in-window stamp does not help once the wall clock is past notAfter
        settlement.SettlementEngine(clock=lambda: LATE).evaluate(**kw(d, vr, d.expected_hash))
