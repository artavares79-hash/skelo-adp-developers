"""T1 end-to-end: Requester -> AcceptanceSpec -> Provider Delivery ->
Verifier -> VerificationResult -> Settlement Decision -> DealRecord.
Positive case (correct result -> PASS -> settlement allowed) and
negative case (one element of the delivery manipulated -> FAIL ->
settlement forbidden), per the Phase-2A task.

AP2/A2A/x402 themselves are NOT implemented here (out of ADP Core
scope, §0/§11/§12 of the spec) — this test simulates the minimal
external facts ADP needs from them: a "mandate-bound acceptanceSpecHash"
(stand-in for the AP2 x-adp.deal_reference constraint) and plain dict
placeholders for the A2A Task / AP2 mandate / x402 settlement objects
that DealRecord references by hash only.
"""
from __future__ import annotations

import json
from pathlib import Path

from adp import dealrecord, models, settlement, state_machine
from adp.canonical import canonicalize, sha256_hex
from adp.crypto import Keypair

ARTIFACTS_DIR = Path(__file__).resolve().parents[1] / "artifacts"

DEAL_ID = "8f14e45f-ceea-467e-9c99-2c8e3b6a1c1f"


def _run_t1(delivery_payload: dict, buyer_kp: Keypair, verifier_kp: Keypair):
    """Runs the full T1 lifecycle for a given delivery payload and
    returns (deal, spec, vr, settlement_result, dealrecord_or_None)."""
    correct_hash = sha256_hex(canonicalize({"totals": {"A": 120.5, "B": 44.0}}))

    unsigned_spec = models.build_acceptance_spec(
        deal_id=DEAL_ID,
        subject_hash=sha256_hex(b"normalize-and-sum-csv-by-category:v1"),
        verification_method={"type": "hash-equals", "algorithm": "sha-256", "canonicalization": "JCS-RFC8785"},
        acceptance_condition={"expectedHash": correct_hash},
        verifier_authorization={"mode": "designated-key", "verifierKeyId": "did:key:buyer-verifier-1",
                                 "verifierPubKey": verifier_kp.public_key_b64u},
        not_before="2026-09-22T10:00:00Z", not_after="2026-09-22T10:10:00Z",
        evidence_requirements=["delivery-hash"], issuer="agent:buyer-a.example",
    )
    spec = models.sign_acceptance_spec(unsigned_spec, buyer_kp)
    spec_hash = models.acceptance_spec_hash(spec)

    deal = state_machine.Deal(DEAL_ID)
    deal.transition(state_machine.DealState.ACCEPTANCE_LOCKED)  # spec signed & (simulated) mandate-bound

    delivery_hash = sha256_hex(canonicalize(delivery_payload))
    deal.transition(state_machine.DealState.DELIVERED)

    # Verifier's own decision logic (outside ADP core, per spec): compare
    # the actual delivery hash to the AcceptanceSpec's expectedHash.
    outcome = "PASS" if delivery_hash == correct_hash else "FAIL"
    unsigned_vr = models.build_verification_result(
        deal_id=DEAL_ID, acceptance_spec_hash=spec_hash, delivery_hash=delivery_hash,
        verifier_id="did:key:buyer-verifier-1", result=outcome,
        evidence_refs=[{"type": "delivery-hash", "hash": delivery_hash}],
        timestamp="2026-09-22T10:04:12Z", nonce="nonce-t1-" + outcome.lower(),
    )
    vr = models.sign_verification_result(unsigned_vr, verifier_kp)

    engine = settlement.SettlementEngine()
    result = engine.evaluate(
        spec=spec, issuer_pubkey_b64u=buyer_kp.public_key_b64u, vr=vr,
        bound_acceptance_spec_hash=spec_hash, actual_delivery_hash=delivery_hash,
    )

    record = None
    if result.decision == settlement.SettlementDecision.ALLOWED:
        deal.transition(state_machine.DealState.VERIFIED_PASS)
        engine.mark_consumed(vr["dealId"], vr["acceptanceSpecHash"])
        deal.transition(state_machine.DealState.SETTLED, settlement=result)
        record = dealrecord.build_deal_record(
            deal_id=DEAL_ID,
            entries=[
                {"type": "a2a.task", "hash": sha256_hex(b"task-b17e4c2a")},
                {"type": "ap2.open_mandate", "hash": sha256_hex(b"pm-open-771")},
                {"type": "adp.acceptance_spec", "hash": spec_hash},
                {"type": "a2a.artifact", "hash": delivery_hash},
                {"type": "adp.verification_result", "hash": models.verification_result_hash(vr)},
                {"type": "x402.settlement", "hash": sha256_hex(b"settle-tx-id-0001")},
            ],
            outcome="SETTLED", verification_result=vr, verifier_pubkey_b64u=verifier_kp.public_key_b64u,
        )
    else:
        deal.transition(state_machine.DealState.VERIFIED_FAIL)
        deal.transition(state_machine.DealState.REJECTED)
        record = dealrecord.build_deal_record(
            deal_id=DEAL_ID,
            entries=[
                {"type": "a2a.task", "hash": sha256_hex(b"task-b17e4c2a")},
                {"type": "ap2.open_mandate", "hash": sha256_hex(b"pm-open-771")},
                {"type": "adp.acceptance_spec", "hash": spec_hash},
                {"type": "a2a.artifact", "hash": delivery_hash},
                {"type": "adp.verification_result", "hash": models.verification_result_hash(vr)},
            ],
            outcome="REJECTED",
        )

    return deal, spec, vr, result, record


def test_t1_positive_pass_then_settled(buyer_keypair, verifier_keypair):
    deal, spec, vr, result, record = _run_t1({"totals": {"A": 120.5, "B": 44.0}}, buyer_keypair, verifier_keypair)
    assert vr["result"] == "PASS"
    assert result.decision == settlement.SettlementDecision.ALLOWED
    assert deal.state == state_machine.DealState.SETTLED
    assert record["outcome"] == "SETTLED"
    assert record["chainHash"]

    ARTIFACTS_DIR.mkdir(exist_ok=True)
    (ARTIFACTS_DIR / "t1_pass_acceptance_spec.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    (ARTIFACTS_DIR / "t1_pass_verification_result.json").write_text(json.dumps(vr, indent=2), encoding="utf-8")
    (ARTIFACTS_DIR / "t1_pass_deal_record.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    (ARTIFACTS_DIR / "t1_pass_summary.json").write_text(json.dumps({
        "dealId": DEAL_ID,
        "acceptanceSpecHash": models.acceptance_spec_hash(spec),
        "deliveryHash": vr["deliveryHash"],
        "verificationResultHash": models.verification_result_hash(vr),
        "settlementDecision": result.decision.value,
        "dealRecordChainHash": record["chainHash"],
        "finalState": deal.state.value,
        "stateHistory": [s.value for s in deal.history],
    }, indent=2), encoding="utf-8")


def test_t1_negative_one_byte_tampered_then_rejected(buyer_keypair, verifier_keypair):
    deal, spec, vr, result, record = _run_t1({"totals": {"A": 120.5, "B": 44.1}}, buyer_keypair, verifier_keypair)
    assert vr["result"] == "FAIL"
    assert result.decision == settlement.SettlementDecision.DENIED
    assert deal.state == state_machine.DealState.REJECTED
    assert record["outcome"] == "REJECTED"

    ARTIFACTS_DIR.mkdir(exist_ok=True)
    (ARTIFACTS_DIR / "t1_fail_verification_result.json").write_text(json.dumps(vr, indent=2), encoding="utf-8")
    (ARTIFACTS_DIR / "t1_fail_deal_record.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    (ARTIFACTS_DIR / "t1_fail_summary.json").write_text(json.dumps({
        "dealId": DEAL_ID,
        "deliveryHash": vr["deliveryHash"],
        "settlementDecision": result.decision.value,
        "settlementReason": result.reason,
        "finalState": deal.state.value,
        "stateHistory": [s.value for s in deal.history],
    }, indent=2), encoding="utf-8")
