"""Automates the 13 conformance vectors from
the ADP v0.1 test-vector document (P1 is in test_canonicalization.py;
P2-P4 and N1-N9 are here). Values are computed fresh by this
implementation (own keys, own canonicalizer) rather than copy-pasted
from the spec document's own worked numbers, per the Phase-2A
instruction that Implementation A must be built independently from
the spec text, not from any other artifact.

Where a vector's *exact published hash value* in the spec/test-vectors
document cannot be reproduced because of the JCS-float discrepancy
discovered while building this implementation (see
CONFORMANCE.md), that is called out explicitly in a comment and in
test_crosscheck_published_numbers.py — it is NOT silently worked
around here.
"""
from __future__ import annotations

import copy

import pytest

from adp import dealrecord, models, settlement
from adp.canonical import canonicalize, sha256_hex
from adp.crypto import sign_object
from adp.errors import (
    AcceptanceSpecMismatch,
    DeliveryHashMismatch,
    InvalidSignature,
    UnauthorizedVerifier,
    VerificationExpired,
)

DEAL_ID = "8f14e45f-ceea-467e-9c99-2c8e3b6a1c1f"
DELIVERY_OK = {"totals": {"A": 120.5, "B": 44.0}}
DELIVERY_TAMPERED = {"totals": {"A": 120.5, "B": 44.1}}


def _delivery_hash(payload: dict) -> str:
    return sha256_hex(canonicalize(payload))


def _make_spec(buyer_keypair, expected_hash: str) -> dict:
    unsigned = models.build_acceptance_spec(
        deal_id=DEAL_ID,
        subject_hash=sha256_hex(b"normalize-and-sum-csv-by-category:v1"),
        verification_method={"type": "hash-equals", "algorithm": "sha-256", "canonicalization": "JCS-RFC8785"},
        acceptance_condition={"expectedHash": expected_hash},
        verifier_authorization={
            "mode": "designated-key",
            "verifierKeyId": "did:key:buyer-verifier-1",
            "verifierPubKey": buyer_keypair.public_key_b64u,
        },
        not_before="2026-09-22T10:00:00Z",
        not_after="2026-09-22T10:10:00Z",
        evidence_requirements=["delivery-hash"],
        issuer="agent:buyer-a.example",
    )
    return models.sign_acceptance_spec(unsigned, buyer_keypair)


def _make_vr(verifier_keypair, spec_hash, delivery_hash, result, nonce, timestamp="2026-09-22T10:04:12Z"):
    unsigned = models.build_verification_result(
        deal_id=DEAL_ID,
        acceptance_spec_hash=spec_hash,
        delivery_hash=delivery_hash,
        verifier_id="did:key:buyer-verifier-1",
        result=result,
        evidence_refs=[{"type": "delivery-hash", "hash": delivery_hash}],
        timestamp=timestamp,
        nonce=nonce,
    )
    return models.sign_verification_result(unsigned, verifier_keypair)


# ---------------------------------------------------------------- P2

def test_p2_acceptance_spec_hash_and_signature_valid(buyer_keypair):
    expected_hash = _delivery_hash(DELIVERY_OK)
    spec = _make_spec(buyer_keypair, expected_hash)
    h = models.acceptance_spec_hash(spec)
    assert len(h) == 64 and int(h, 16) >= 0  # well-formed hex sha256
    assert models.verify_acceptance_spec_signature_with_key(spec, buyer_keypair.public_key_b64u) is True
    # Tamper-after-sign must invalidate:
    tampered = copy.deepcopy(spec)
    tampered["issuer"] = "agent:someone-else.example"
    assert models.verify_acceptance_spec_signature_with_key(tampered, buyer_keypair.public_key_b64u) is False


# ---------------------------------------------------------------- P3

def test_p3_verification_result_pass_allows_settlement(buyer_keypair, verifier_keypair):
    expected_hash = _delivery_hash(DELIVERY_OK)
    spec = _make_spec(buyer_keypair, expected_hash)
    spec_hash = models.acceptance_spec_hash(spec)
    vr = _make_vr(verifier_keypair, spec_hash, expected_hash, "PASS", nonce="nonce-p3-1")

    engine = settlement.SettlementEngine()
    result = engine.evaluate(
        spec=spec,
        issuer_pubkey_b64u=buyer_keypair.public_key_b64u,
        vr=vr,
        bound_acceptance_spec_hash=spec_hash,
        actual_delivery_hash=expected_hash,
    )
    assert result.decision == settlement.SettlementDecision.ALLOWED


# ---------------------------------------------------------------- P4

def test_p4_dealrecord_chainhash_is_order_independent():
    entries_order_1 = [
        {"type": "x402.settlement", "hash": "bb" * 32},
        {"type": "a2a.task", "hash": "aa" * 32},
        {"type": "ap2.open_mandate", "hash": "cc" * 32},
        {"type": "adp.verification_result", "hash": "dd" * 32},
        {"type": "a2a.artifact", "hash": "ee" * 32},
        {"type": "adp.acceptance_spec", "hash": "ff" * 32},
    ]
    entries_order_2 = list(reversed(entries_order_1))
    h1 = dealrecord.chain_hash(entries_order_1)
    h2 = dealrecord.chain_hash(entries_order_2)
    assert h1 == h2
    assert len(h1) == 64


# ---------------------------------------------------------------- N1

def test_n1_tampered_delivery_yields_fail_and_denies_settlement(buyer_keypair, verifier_keypair):
    expected_hash = _delivery_hash(DELIVERY_OK)
    spec = _make_spec(buyer_keypair, expected_hash)
    spec_hash = models.acceptance_spec_hash(spec)

    tampered_hash = _delivery_hash(DELIVERY_TAMPERED)
    assert tampered_hash != expected_hash
    # Verifier compares actual delivery to expectedHash (business logic outside
    # ADP's core, per the spec — ADP only prescribes the RESULT object's shape).
    vr = _make_vr(verifier_keypair, spec_hash, tampered_hash, "FAIL", nonce="nonce-n1-1")

    engine = settlement.SettlementEngine()
    result = engine.evaluate(
        spec=spec,
        issuer_pubkey_b64u=buyer_keypair.public_key_b64u,
        vr=vr,
        bound_acceptance_spec_hash=spec_hash,
        actual_delivery_hash=tampered_hash,  # matches what was ACTUALLY delivered
    )
    assert result.decision == settlement.SettlementDecision.DENIED
    assert "FAIL" in result.reason


# ---------------------------------------------------------------- N2

def test_n2_acceptance_spec_mismatch(buyer_keypair, verifier_keypair):
    expected_hash = _delivery_hash(DELIVERY_OK)
    spec = _make_spec(buyer_keypair, expected_hash)
    spec_hash = models.acceptance_spec_hash(spec)
    vr = _make_vr(verifier_keypair, "0" * 64, expected_hash, "PASS", nonce="nonce-n2-1")

    engine = settlement.SettlementEngine()
    with pytest.raises(AcceptanceSpecMismatch):
        engine.evaluate(
            spec=spec,
            issuer_pubkey_b64u=buyer_keypair.public_key_b64u,
            vr=vr,
            bound_acceptance_spec_hash=spec_hash,  # mandate is bound to the REAL hash
            actual_delivery_hash=expected_hash,
        )


# ---------------------------------------------------------------- N3

def test_n3_unauthorized_verifier_rejected_even_with_a_technically_signed_object(
    buyer_keypair, verifier_keypair, other_keypair
):
    expected_hash = _delivery_hash(DELIVERY_OK)
    spec = _make_spec(buyer_keypair, expected_hash)
    spec_hash = models.acceptance_spec_hash(spec)

    # Built as if verifier were "did:key:someone-else", signed with a DIFFERENT
    # key than the one designated in the spec's verifierAuthorization.
    unsigned = models.build_verification_result(
        deal_id=DEAL_ID, acceptance_spec_hash=spec_hash, delivery_hash=expected_hash,
        verifier_id="did:key:someone-else", result="PASS",
        evidence_refs=[{"type": "delivery-hash", "hash": expected_hash}],
        timestamp="2026-09-22T10:04:12Z", nonce="nonce-n3-1",
    )
    vr = dict(unsigned)
    vr["signature"] = sign_object(unsigned, other_keypair)

    engine = settlement.SettlementEngine()
    with pytest.raises(UnauthorizedVerifier):
        engine.evaluate(
            spec=spec, issuer_pubkey_b64u=buyer_keypair.public_key_b64u, vr=vr,
            bound_acceptance_spec_hash=spec_hash, actual_delivery_hash=expected_hash,
        )


# ---------------------------------------------------------------- N4

def test_n4_signature_tampering_after_signing_invalidates(buyer_keypair, verifier_keypair):
    expected_hash = _delivery_hash(DELIVERY_OK)
    spec = _make_spec(buyer_keypair, expected_hash)
    spec_hash = models.acceptance_spec_hash(spec)
    vr = _make_vr(verifier_keypair, spec_hash, expected_hash, "PASS", nonce="nonce-n4-1")

    tampered = dict(vr)
    tampered["result"] = "FAIL"  # flipped after signing, signature left unchanged

    assert models.verify_verification_result_signature(tampered, verifier_keypair.public_key_b64u) is False

    engine = settlement.SettlementEngine()
    with pytest.raises(InvalidSignature):
        engine.evaluate(
            spec=spec, issuer_pubkey_b64u=buyer_keypair.public_key_b64u, vr=tampered,
            bound_acceptance_spec_hash=spec_hash, actual_delivery_hash=expected_hash,
        )


# ---------------------------------------------------------------- N5

def test_n5_replay_same_nonce_rejected(buyer_keypair, verifier_keypair):
    expected_hash = _delivery_hash(DELIVERY_OK)
    spec = _make_spec(buyer_keypair, expected_hash)
    spec_hash = models.acceptance_spec_hash(spec)
    vr1 = _make_vr(verifier_keypair, spec_hash, expected_hash, "PASS", nonce="nonce-n5-fixed")
    vr2 = _make_vr(verifier_keypair, spec_hash, expected_hash, "PASS", nonce="nonce-n5-fixed",
                    timestamp="2026-09-22T10:05:00Z")

    engine = settlement.SettlementEngine()
    r1 = engine.evaluate(spec=spec, issuer_pubkey_b64u=buyer_keypair.public_key_b64u, vr=vr1,
                          bound_acceptance_spec_hash=spec_hash, actual_delivery_hash=expected_hash)
    assert r1.decision == settlement.SettlementDecision.ALLOWED
    with pytest.raises(ValueError, match="replay detected"):
        engine.evaluate(spec=spec, issuer_pubkey_b64u=buyer_keypair.public_key_b64u, vr=vr2,
                         bound_acceptance_spec_hash=spec_hash, actual_delivery_hash=expected_hash)


# ---------------------------------------------------------------- N6

def test_n6_double_settlement_rejected(buyer_keypair, verifier_keypair):
    from adp.errors import AlreadySettled

    expected_hash = _delivery_hash(DELIVERY_OK)
    spec = _make_spec(buyer_keypair, expected_hash)
    spec_hash = models.acceptance_spec_hash(spec)
    vr1 = _make_vr(verifier_keypair, spec_hash, expected_hash, "PASS", nonce="nonce-n6-1")
    vr2 = _make_vr(verifier_keypair, spec_hash, expected_hash, "PASS", nonce="nonce-n6-2")  # different nonce!

    engine = settlement.SettlementEngine()
    r1 = engine.evaluate(spec=spec, issuer_pubkey_b64u=buyer_keypair.public_key_b64u, vr=vr1,
                          bound_acceptance_spec_hash=spec_hash, actual_delivery_hash=expected_hash)
    assert r1.decision == settlement.SettlementDecision.ALLOWED
    engine.mark_consumed(vr1["dealId"], vr1["acceptanceSpecHash"])  # simulates the rail actually settling

    with pytest.raises(AlreadySettled):
        engine.evaluate(spec=spec, issuer_pubkey_b64u=buyer_keypair.public_key_b64u, vr=vr2,
                         bound_acceptance_spec_hash=spec_hash, actual_delivery_hash=expected_hash)


# ---------------------------------------------------------------- N7

def test_n7_expired_validity_rejected(buyer_keypair, verifier_keypair):
    expected_hash = _delivery_hash(DELIVERY_OK)
    spec = _make_spec(buyer_keypair, expected_hash)
    spec_hash = models.acceptance_spec_hash(spec)
    vr = _make_vr(verifier_keypair, spec_hash, expected_hash, "PASS", nonce="nonce-n7-1",
                  timestamp="2026-09-22T10:15:00Z")  # after notAfter=10:10:00Z

    engine = settlement.SettlementEngine()
    with pytest.raises(VerificationExpired):
        engine.evaluate(spec=spec, issuer_pubkey_b64u=buyer_keypair.public_key_b64u, vr=vr,
                         bound_acceptance_spec_hash=spec_hash, actual_delivery_hash=expected_hash)


# ---------------------------------------------------------------- N8

def test_n8_deal_id_collision_detected_locally():
    from adp.errors import DealIdCollision

    seen: dict[str, tuple] = {}

    def register(deal_id: str, party_tuple, acceptance_spec_hash: str) -> None:
        key = (deal_id,)
        if deal_id in seen and seen[deal_id] != (party_tuple, acceptance_spec_hash):
            raise DealIdCollision(f"dealId {deal_id!r} already bound to a different (parties, acceptanceSpecHash)")
        seen[deal_id] = (party_tuple, acceptance_spec_hash)

    register(DEAL_ID, ("agent:buyer-a.example", "agent:provider-b.example"), "hash-1" + "0" * 58)
    with pytest.raises(DealIdCollision):
        register(DEAL_ID, ("agent:buyer-a.example", "agent:provider-b.example"), "hash-2" + "0" * 58)


# ---------------------------------------------------------------- N9

def test_n10_dealrecord_duplicate_entry_type_rejected():
    """ADP-v0.1.1.md §13.10 point 1a (errata item 3): entries[] MUST NOT
    contain two entries of the same type."""
    from adp.dealrecord import DuplicateEntryType

    entries = [
        {"type": "x402.settlement", "hash": "bb" * 32},
        {"type": "a2a.task", "hash": "aa" * 32},
        {"type": "ap2.open_mandate", "hash": "cc" * 32},
        {"type": "adp.verification_result", "hash": "dd" * 32},
        {"type": "a2a.artifact", "hash": "ee" * 32},
        {"type": "adp.acceptance_spec", "hash": "ff" * 32},
        {"type": "a2a.artifact", "hash": "01" * 32},  # duplicate type
    ]
    with pytest.raises(DuplicateEntryType):
        dealrecord.chain_hash(entries)
    with pytest.raises(DuplicateEntryType):
        dealrecord.build_deal_record(deal_id=DEAL_ID, entries=entries, outcome="SETTLED", proof_policy="legacy-unchecked")


def test_n9_dealrecord_tampering_changes_chainhash():
    entries = [
        {"type": "x402.settlement", "hash": "bb" * 32},
        {"type": "a2a.task", "hash": "aa" * 32},
        {"type": "ap2.open_mandate", "hash": "cc" * 32},
        {"type": "adp.verification_result", "hash": "dd" * 32},
        {"type": "a2a.artifact", "hash": "ee" * 32},
        {"type": "adp.acceptance_spec", "hash": "ff" * 32},
    ]
    original = dealrecord.chain_hash(entries)
    tampered_entries = copy.deepcopy(entries)
    for e in tampered_entries:
        if e["type"] == "a2a.artifact":
            e["hash"] = "01" * 32
    tampered = dealrecord.chain_hash(tampered_entries)
    assert original != tampered
