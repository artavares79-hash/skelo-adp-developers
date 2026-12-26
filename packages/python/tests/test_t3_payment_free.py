"""T3 -- payment-free deal, from agreement to successful close (ADP v0.1.2 payment-free profile).

Scenario (illustrative, insurance): an insurer asks a review agent to check a claims workbook (Excel). The workbook is NOT
processed by ADP. It is represented by a JSON manifest carrying the SHA-256 of the original file's bytes, so the existing
JCS/hash machinery applies unchanged. No wallet, AP2 mandate, payment rail or payment object appears anywhere.

How to read this file
- Every test is a regular test (no xfail). The three Phase-1 expectations (T3-08, T3-11, T3-14) now pass for real.
- The same cases also run from the language-neutral vector file ../conformance-v012/t3-payment-free-vectors.json (TypeScript runs it too).
The local helpers below are test code, not part of the ADP core.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from adp import dealrecord, models, settlement, state_machine
from adp.canonical import CanonicalizationError, canonicalize, sha256_hex
from adp.crypto import Keypair, sign_object, verify_object_signature
from adp.errors import AcceptanceSpecMismatch, AlreadySettled, DeliveryHashMismatch, InvalidSignature, UnauthorizedVerifier

DEAL_ID = "3c1f6a52-7d0e-4b8a-9a52-6f2f0b1d7e33"
NOT_BEFORE, NOT_AFTER = "2026-10-29T09:00:00Z", "2026-10-29T10:00:00Z"
PAYMENT_WORDS = ("payment", "amount", "payee", "currency", "wallet", "price", "mandate", "x402", "ap2", "erc")

WORKBOOK = b"PK\x03\x04 synthetic xlsx bytes: claims workbook v1"      # stands for the original Excel file; never parsed


def _kp(kid, n):
    return Keypair.from_seed(kid, bytes([n]) * 32)                    # TEST-ONLY deterministic keys


@pytest.fixture
def insurer(): return _kp("agent:insurer.example", 1)


@pytest.fixture
def reviewer(): return _kp("did:key:claims-reviewer-1", 2)             # designated verifier (a person or a deterministic service)


@pytest.fixture
def provider(): return _kp("agent:review-agent.example", 3)


def file_manifest(files: dict) -> dict:
    """Test-local helper. The manifest is what ADP binds: name, SHA-256 of the ORIGINAL bytes, size (integers only)."""
    return {"manifestVersion": "adp-file-manifest/0.1",
            "files": [{"name": n, "sha256": sha256_hex(b), "size": len(b)} for n, b in sorted(files.items())]}


def report_for(manifest_hash: str, flagged=(3, 7)) -> dict:
    return {"reportVersion": "claims-review/0.1", "inputManifestHash": manifest_hash, "flaggedRows": list(flagged)}


class Deal3:
    """Builds the T3 objects. Everything is derived from bytes; nothing is hard-coded except the synthetic inputs."""
    def __init__(self, insurer, reviewer, workbook=WORKBOOK, flagged=(3, 7)):
        self.insurer, self.reviewer = insurer, reviewer
        self.manifest = file_manifest({"claims.xlsx": workbook})
        self.manifest_hash = sha256_hex(canonicalize(self.manifest))
        self.expected_report = report_for(self.manifest_hash, flagged)
        self.expected_hash = sha256_hex(canonicalize(self.expected_report))
        unsigned = models.build_acceptance_spec(
            deal_id=DEAL_ID, subject_hash=self.manifest_hash,
            verification_method={"type": "hash-equals", "algorithm": "sha-256", "canonicalization": "JCS-RFC8785"},
            acceptance_condition={"expectedHash": self.expected_hash},
            verifier_authorization={"mode": "designated-key", "verifierKeyId": reviewer.kid, "verifierPubKey": reviewer.public_key_b64u},
            not_before=NOT_BEFORE, not_after=NOT_AFTER, evidence_requirements=["delivery-hash"], issuer=insurer.kid)
        self.spec = models.sign_acceptance_spec(unsigned, insurer)
        self.spec_hash = models.acceptance_spec_hash(self.spec)

    def verification(self, delivered_report, nonce="nonce-t3-1", result=None, refs=None):
        delivery_hash = sha256_hex(canonicalize(delivered_report))
        outcome = result or ("PASS" if delivery_hash == self.expected_hash else "FAIL")
        unsigned = models.build_verification_result(
            deal_id=DEAL_ID, acceptance_spec_hash=self.spec_hash, delivery_hash=delivery_hash, verifier_id=self.reviewer.kid, result=outcome,
            evidence_refs=[{"type": "delivery-hash", "hash": delivery_hash}] if refs is None else refs, timestamp="2026-10-29T09:30:00Z", nonce=nonce)
        return models.sign_verification_result(unsigned, self.reviewer), delivery_hash

    def evaluate(self, engine, vr, delivery_hash, bound=None, spec=None):
        return engine.evaluate(spec=spec or self.spec, issuer_pubkey_b64u=self.insurer.public_key_b64u, vr=vr,
                               bound_acceptance_spec_hash=bound or self.spec_hash, actual_delivery_hash=delivery_hash)


def walk(deal_states):
    deal = state_machine.Deal(DEAL_ID)
    for s in deal_states: deal.transition(s)
    return deal


S = state_machine.DealState


# ------------------------------------------------------------------ what already worked in v0.1.1 and still does (no payment object anywhere)

def test_t3_01_core_flow_runs_from_agreement_to_close_without_any_payment_object(insurer, reviewer):
    d = Deal3(insurer, reviewer)
    blob = repr(d.spec).lower()
    assert not any(w in blob for w in PAYMENT_WORDS), "core AcceptanceSpec carries a payment-ish word"
    deal = walk([S.ACCEPTANCE_LOCKED, S.DELIVERED])
    vr, dh = d.verification(d.expected_report)
    assert not any(w in repr(vr).lower() for w in PAYMENT_WORDS)
    engine = settlement.SettlementEngine()
    result = d.evaluate(engine, vr, dh)
    assert result.decision == settlement.SettlementDecision.ALLOWED
    deal.transition(S.VERIFIED_PASS); engine.mark_consumed(DEAL_ID, d.spec_hash); deal.transition(S.SETTLED, settlement=result)
    assert deal.is_terminal and deal.state == S.SETTLED


def test_t3_02_excel_is_bound_by_manifest_of_original_bytes(insurer, reviewer):
    d = Deal3(insurer, reviewer)
    assert d.spec["subjectHash"] == d.manifest_hash
    assert d.manifest["files"][0]["sha256"] == sha256_hex(WORKBOOK)           # hash of the ORIGINAL file, not of any parsed content
    other = Deal3(insurer, reviewer, workbook=WORKBOOK[:-1] + b"X")             # one byte changed in the workbook
    assert other.manifest_hash != d.manifest_hash and other.expected_hash != d.expected_hash
    with pytest.raises(CanonicalizationError):                                 # why a manifest is needed: raw bytes are not JSON
        canonicalize(WORKBOOK)


def test_t3_03_wrong_delivery_is_failed_denied_and_rejected(insurer, reviewer):
    d = Deal3(insurer, reviewer)
    bad = report_for(d.manifest_hash, flagged=(3, 8))                          # a different finding
    vr, dh = d.verification(bad)
    assert vr["result"] == "FAIL"
    engine = settlement.SettlementEngine()
    assert d.evaluate(engine, vr, dh).decision == settlement.SettlementDecision.DENIED
    deal = walk([S.ACCEPTANCE_LOCKED, S.DELIVERED, S.VERIFIED_FAIL, S.REJECTED])
    assert deal.state == S.REJECTED and deal.is_terminal


def test_t3_04_tampering_replay_and_double_use_are_refused_without_ap2(insurer, reviewer, provider):
    d = Deal3(insurer, reviewer)
    vr, dh = d.verification(d.expected_report)
    engine = settlement.SettlementEngine()
    assert d.evaluate(engine, vr, dh).decision == settlement.SettlementDecision.ALLOWED
    with pytest.raises(ValueError):                                            # same (dealId, verifierId, nonce) again
        d.evaluate(engine, vr, dh)
    engine.mark_consumed(DEAL_ID, d.spec_hash)
    vr2, dh2 = d.verification(d.expected_report, nonce="nonce-t3-2")
    with pytest.raises(AlreadySettled):                                        # fresh nonce, same deal: single consumption
        d.evaluate(engine, vr2, dh2)
    fresh = settlement.SettlementEngine()
    with pytest.raises(DeliveryHashMismatch):                                  # the delivery presented is not the one verified
        d.evaluate(fresh, vr, sha256_hex(b"something else"))
    impostor = _kp("did:key:impostor", 9)
    forged_unsigned = models.build_verification_result(deal_id=DEAL_ID, acceptance_spec_hash=d.spec_hash, delivery_hash=dh, verifier_id=impostor.kid,
                                                       result="PASS", evidence_refs=[{"type": "delivery-hash", "hash": dh}], timestamp="2026-10-29T09:31:00Z", nonce="n-forged")
    with pytest.raises(UnauthorizedVerifier):
        d.evaluate(settlement.SettlementEngine(), models.sign_verification_result(forged_unsigned, impostor), dh)


# ------------------------------------------------------------------ binding of acceptanceSpecHash WITHOUT an AP2 mandate


def test_t3_05_the_bound_hash_is_an_external_input_any_trust_anchor_may_supply(insurer, reviewer):
    """The engine takes `bound_acceptance_spec_hash` from the caller; AP2 is only one possible source (spec §3.5/§11)."""
    d = Deal3(insurer, reviewer)
    vr, dh = d.verification(d.expected_report)
    swapped = Deal3(insurer, reviewer, flagged=(1,))                           # a different, validly issuer-signed spec for the same dealId
    with pytest.raises(AcceptanceSpecMismatch):
        d.evaluate(settlement.SettlementEngine(), vr, dh, bound=swapped.spec_hash)


def test_t3_06_provider_countersignature_does_not_change_the_spec_hash(insurer, reviewer, provider):
    d = Deal3(insurer, reviewer)
    acked = models.sign_provider_ack(d.spec, provider)
    assert models.acceptance_spec_hash(acked) == d.spec_hash
    assert models.verify_provider_ack(acked, provider.public_key_b64u)
    assert not models.verify_provider_ack(d.spec, provider.public_key_b64u)                 # no ack at all
    altered = Deal3(insurer, reviewer, flagged=(1,))
    transplanted = dict(altered.spec, providerAck=acked["providerAck"])                      # genuine ack of ANOTHER agreement
    assert not models.verify_provider_ack(transplanted, provider.public_key_b64u)


def test_t3_07_default_behaviour_is_unchanged_a_garbage_ack_is_ignored_unless_the_profile_requires_it(insurer, reviewer, provider):
    """Backward compatibility: callers that do not pass require_provider_ack see exactly the v0.1.1 behaviour."""
    d = Deal3(insurer, reviewer)
    bad_ack = dict(d.spec, providerAck={"kid": provider.kid, "sig": "AAAA"})
    vr, dh = d.verification(d.expected_report)
    assert d.evaluate(settlement.SettlementEngine(), vr, dh, spec=bad_ack).decision == settlement.SettlementDecision.ALLOWED


def _profile(d, vr, dh, spec, key):
    return settlement.SettlementEngine().evaluate(spec=spec, issuer_pubkey_b64u=d.insurer.public_key_b64u, vr=vr, bound_acceptance_spec_hash=d.spec_hash,
                                                  actual_delivery_hash=dh, require_provider_ack=key)


def test_t3_08_payment_free_profile_requires_a_valid_provider_ack(insurer, reviewer, provider):
    d = Deal3(insurer, reviewer)
    vr, dh = d.verification(d.expected_report)
    key = provider.public_key_b64u
    valid = models.sign_provider_ack(d.spec, provider)
    assert _profile(d, vr, dh, valid, key).decision == settlement.SettlementDecision.ALLOWED
    with pytest.raises(InvalidSignature, match="missing"):
        _profile(d, vr, dh, d.spec, key)                                                     # no ack
    with pytest.raises(InvalidSignature):
        _profile(d, vr, dh, dict(d.spec, providerAck={"kid": provider.kid, "sig": "AAAA"}), key)          # garbage signature
    other = models.sign_provider_ack(Deal3(insurer, reviewer, flagged=(1,)).spec, provider)
    with pytest.raises(InvalidSignature):
        _profile(d, vr, dh, dict(d.spec, providerAck=other["providerAck"]), key)             # ack belongs to a different agreement
    third = _kp("agent:third.example", 4)
    forged = models.sign_provider_ack(d.spec, third); forged["providerAck"]["kid"] = provider.kid
    with pytest.raises(InvalidSignature):
        _profile(d, vr, dh, forged, key)                                                     # wrong key claiming the provider's kid
    with pytest.raises(InvalidSignature, match="issuer"):
        _profile(d, vr, dh, models.sign_provider_ack(d.spec, insurer), insurer.public_key_b64u)           # self-countersignature


def test_t3_08b_ack_must_cover_the_exact_agreement_even_after_the_issuer_re_signs(insurer, reviewer, provider):
    d = Deal3(insurer, reviewer)
    acked = models.sign_provider_ack(d.spec, provider)
    body = {k: v for k, v in acked.items() if k not in ("signature", "providerAck")}
    body["validity"] = {"notBefore": NOT_BEFORE, "notAfter": "2026-10-29T11:00:00Z"}                   # the issuer quietly extends the window
    resigned = models.sign_acceptance_spec(body, insurer); resigned["providerAck"] = acked["providerAck"]
    new_hash = models.acceptance_spec_hash(resigned)
    unsigned = models.build_verification_result(deal_id=DEAL_ID, acceptance_spec_hash=new_hash, delivery_hash=sha256_hex(canonicalize(d.expected_report)),
                                                verifier_id=reviewer.kid, result="PASS", evidence_refs=[{"type": "delivery-hash", "hash": sha256_hex(canonicalize(d.expected_report))}],
                                                timestamp="2026-10-29T09:30:00Z", nonce="n-resigned")
    vr = models.sign_verification_result(unsigned, reviewer)
    with pytest.raises(InvalidSignature):
        settlement.SettlementEngine().evaluate(spec=resigned, issuer_pubkey_b64u=insurer.public_key_b64u, vr=vr, bound_acceptance_spec_hash=new_hash,
                                               actual_delivery_hash=vr["deliveryHash"], require_provider_ack=provider.public_key_b64u)


# ------------------------------------------------------------------ DealRecord and payment-neutral authorization

def _entries(d, vr, dh, extra=()):
    return [{"type": "adp.acceptance_spec", "hash": d.spec_hash}, {"type": "adp.verification_result", "hash": models.verification_result_hash(vr)},
            {"type": "a2a.artifact", "hash": dh}, *extra]


def test_t3_09_a_record_without_any_authorization_entry_is_still_refused(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    with pytest.raises(dealrecord.DealRecordError, match="ap2"):
        dealrecord.build_deal_record(deal_id=DEAL_ID, entries=_entries(d, vr, dh), outcome="SETTLED", verification_result=vr, verifier_pubkey_b64u=reviewer.public_key_b64u)           # authorization is still mandatory


def test_t3_10_the_error_names_both_accepted_authorization_kinds(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    with pytest.raises(dealrecord.DealRecordError, match="adp.owner_authorization"):
        dealrecord.build_deal_record(deal_id=DEAL_ID, entries=_entries(d, vr, dh), outcome="SETTLED", verification_result=vr, verifier_pubkey_b64u=reviewer.public_key_b64u)


def test_t3_11_payment_free_dealrecord_with_neutral_authorization_is_valid(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    neutral = [{"type": "adp.owner_authorization", "hash": sha256_hex(b"insurer-claims-office-authorization:v1")}]
    record = dealrecord.build_deal_record(deal_id=DEAL_ID, entries=_entries(d, vr, dh, neutral), outcome="SETTLED", verification_result=vr, verifier_pubkey_b64u=reviewer.public_key_b64u)
    assert record["outcome"] == "SETTLED" and not any(e["type"].startswith(("ap2.", "x402.", "erc8183.")) for e in record["entries"])
    assert record["recordVersion"] == "adp-record/0.1"


def test_t3_12_existing_ap2_records_stay_valid_and_chain_hash_is_unchanged(insurer, reviewer):
    d = Deal3(insurer, reviewer); vr, dh = d.verification(d.expected_report)
    ap2 = [{"type": "ap2.open_mandate", "hash": sha256_hex(b"pm-open-771")}, {"type": "x402.settlement", "hash": sha256_hex(b"settle-tx-0001")}]
    record = dealrecord.build_deal_record(deal_id=DEAL_ID, entries=_entries(d, vr, dh, ap2), outcome="SETTLED", verification_result=vr, verifier_pubkey_b64u=reviewer.public_key_b64u)
    assert record["recordVersion"] == "adp-record/0.1"
    assert record["chainHash"] == dealrecord.chain_hash(list(reversed(_entries(d, vr, dh, ap2))))   # order-independent (sorted by type)
    assert dealrecord.REQUIRED_ENTRY_TYPE_PREFIXES == ("adp.acceptance_spec", "adp.verification_result", "ap2.", "a2a.artifact")   # v0.1.1 constant kept


# ------------------------------------------------------------------ evidence requirements (spec §4.7)

def test_t3_13_unmet_evidence_is_denied_with_a_named_reason(insurer, reviewer):
    d = Deal3(insurer, reviewer)
    vr, dh = d.verification(d.expected_report, refs=[])
    result = d.evaluate(settlement.SettlementEngine(), vr, dh)
    assert result.decision == settlement.SettlementDecision.DENIED and result.reason.startswith(models.EVIDENCE_UNMET)


def test_t3_14_missing_required_evidence_must_not_allow_release(insurer, reviewer):
    d = Deal3(insurer, reviewer)
    vr, dh = d.verification(d.expected_report, refs=[])
    assert d.evaluate(settlement.SettlementEngine(), vr, dh).decision == settlement.SettlementDecision.DENIED


def test_t3_15_chain_hash_of_a_payment_free_entry_set_equals_the_typescript_reference():
    """Literal computed independently with typescript-reference/dist/src/dealRecord.js on 2026-10-29 (also re-checked by the TS suite)."""
    entries = [{"type": "adp.acceptance_spec", "hash": sha256_hex(b"t3-spec")}, {"type": "adp.verification_result", "hash": sha256_hex(b"t3-vr")},
               {"type": "a2a.artifact", "hash": sha256_hex(b"t3-delivery")}, {"type": "adp.owner_authorization", "hash": sha256_hex(b"t3-auth")}]
    assert dealrecord.chain_hash(entries) == "a404bfef6110025fb1c2863fd9106301aa13b4e2e1a1b07ce8a3dd0096ec9358"


@pytest.mark.parametrize("refs, why", [
    ([{"type": "deliveryHash", "hash": "a" * 64}], "wrong type name"),
    ([{"type": "delivery-hash", "hash": "A" * 64}], "uppercase hex"),
    ([{"type": "delivery-hash", "hash": "abc"}], "short hash"),
    ([{"type": "delivery-hash"}], "no hash"),
    ([{"hash": "a" * 64}], "no type"),
    (["delivery-hash"], "not an object"),
])
def test_t3_16_malformed_or_wrong_evidence_is_denied(insurer, reviewer, refs, why):
    d = Deal3(insurer, reviewer)
    vr, dh = d.verification(d.expected_report, refs=refs)
    result = d.evaluate(settlement.SettlementEngine(), vr, dh)
    assert result.decision == settlement.SettlementDecision.DENIED, why


def test_t3_17_delivery_hash_evidence_must_point_at_the_verified_delivery(insurer, reviewer):
    d = Deal3(insurer, reviewer)
    vr, dh = d.verification(d.expected_report, refs=[{"type": "delivery-hash", "hash": sha256_hex(b"another delivery")}])
    result = d.evaluate(settlement.SettlementEngine(), vr, dh)
    assert result.decision == settlement.SettlementDecision.DENIED and "does not equal" in result.reason


def test_t3_18_extra_wellformed_evidence_is_allowed_and_a_denied_result_does_not_burn_the_nonce(insurer, reviewer):
    d = Deal3(insurer, reviewer)
    engine = settlement.SettlementEngine()
    bad, dh = d.verification(d.expected_report, refs=[], nonce="same-nonce")
    assert d.evaluate(engine, bad, dh).decision == settlement.SettlementDecision.DENIED
    good, dh = d.verification(d.expected_report, nonce="same-nonce", refs=[{"type": "delivery-hash", "hash": sha256_hex(canonicalize(d.expected_report))},
                                                                         {"type": "reviewer-note", "hash": sha256_hex(b"note")}])
    assert d.evaluate(engine, good, dh).decision == settlement.SettlementDecision.ALLOWED        # same nonce is still usable


def test_t3_19_legacy_policy_is_explicit_and_never_the_default(insurer, reviewer):
    d = Deal3(insurer, reviewer)
    vr, dh = d.verification(d.expected_report, refs=[])
    legacy = settlement.SettlementEngine().evaluate(spec=d.spec, issuer_pubkey_b64u=insurer.public_key_b64u, vr=vr, bound_acceptance_spec_hash=d.spec_hash,
                                                    actual_delivery_hash=dh, evidence_policy="legacy-unchecked")
    assert legacy.decision == settlement.SettlementDecision.ALLOWED
    with pytest.raises(ValueError):
        settlement.SettlementEngine().evaluate(spec=d.spec, issuer_pubkey_b64u=insurer.public_key_b64u, vr=vr, bound_acceptance_spec_hash=d.spec_hash,
                                               actual_delivery_hash=dh, evidence_policy="whatever")


def test_t3_20_sandboxed_test_suite_requires_the_execution_log_hash(insurer, reviewer):
    unsigned = models.build_acceptance_spec(
        deal_id=DEAL_ID, subject_hash=sha256_hex(b"suite-subject"),
        verification_method={"type": "sandboxed-test-suite", "testSuiteHash": sha256_hex(b"suite"), "sandboxProfile": {"maxRuntimeSeconds": 30, "maxMemoryMB": 512, "network": "none"}},
        acceptance_condition={"requiredExitCode": 0},
        verifier_authorization={"mode": "designated-key", "verifierKeyId": reviewer.kid, "verifierPubKey": reviewer.public_key_b64u},
        not_before=NOT_BEFORE, not_after=NOT_AFTER, evidence_requirements=["delivery-hash"], issuer=insurer.kid)
    spec = models.sign_acceptance_spec(unsigned, insurer); spec_hash = models.acceptance_spec_hash(spec)
    dh = sha256_hex(b"delivery")

    def run(refs):
        vr = models.sign_verification_result(models.build_verification_result(deal_id=DEAL_ID, acceptance_spec_hash=spec_hash, delivery_hash=dh, verifier_id=reviewer.kid,
                                             result="PASS", evidence_refs=refs, timestamp="2026-10-29T09:30:00Z", nonce="n-" + str(len(refs))), reviewer)
        return settlement.SettlementEngine().evaluate(spec=spec, issuer_pubkey_b64u=insurer.public_key_b64u, vr=vr, bound_acceptance_spec_hash=spec_hash, actual_delivery_hash=dh)
    assert run([{"type": "delivery-hash", "hash": dh}]).decision == settlement.SettlementDecision.DENIED
    assert run([{"type": "delivery-hash", "hash": dh}, {"type": "test-execution-log-hash", "hash": sha256_hex(b"log")}]).decision == settlement.SettlementDecision.ALLOWED


# ------------------------------------------------------------------ complete payment-free insurance order, incl. the closing proof

def test_t3_21_complete_payment_free_insurance_order_with_valid_closing_record(insurer, reviewer, provider):
    """Agreement -> countersignature -> lock -> delivery -> verification -> release -> closing DealRecord, then an auditor re-derives
    everything from the published objects alone. No payment, wallet, AP2 mandate or rail appears anywhere."""
    d = Deal3(insurer, reviewer)
    spec = models.sign_provider_ack(d.spec, provider)                                        # provider accepts exactly this agreement
    deal = walk([S.ACCEPTANCE_LOCKED, S.DELIVERED])
    vr, dh = d.verification(d.expected_report)
    engine = settlement.SettlementEngine()
    result = engine.evaluate(spec=spec, issuer_pubkey_b64u=insurer.public_key_b64u, vr=vr, bound_acceptance_spec_hash=d.spec_hash, actual_delivery_hash=dh,
                             require_provider_ack=provider.public_key_b64u)
    assert result.decision == settlement.SettlementDecision.ALLOWED
    deal.transition(S.VERIFIED_PASS); engine.mark_consumed(DEAL_ID, d.spec_hash); deal.transition(S.SETTLED, settlement=result)
    authorization = {"type": "adp.owner_authorization", "hash": sha256_hex(canonicalize({"office": "claims", "scope": "review-claims-workbook:v1"}))}
    ack_entry = {"type": "adp.provider_ack", "hash": sha256_hex(canonicalize(spec["providerAck"]))}
    record = dealrecord.build_deal_record(deal_id=DEAL_ID, entries=_entries(d, vr, dh, [authorization, ack_entry]), outcome="SETTLED", verification_result=vr, verifier_pubkey_b64u=reviewer.public_key_b64u)
    blob = repr((spec, vr, record)).lower()
    assert not any(w in blob for w in ("payment", "wallet", "x402", "ap2.", "erc8183", "amount", "payee", "currency")), "a payment-ish word appears in the deal"
    # --- auditor, holding only the published objects and the three public keys ---
    assert models.acceptance_spec_hash(spec) == vr["acceptanceSpecHash"] == d.spec_hash
    assert models.verify_acceptance_spec_signature_with_key(spec, insurer.public_key_b64u) and models.verify_provider_ack(spec, provider.public_key_b64u)
    assert verify_object_signature({k: v for k, v in vr.items() if k != "signature"}, vr["signature"], reviewer.public_key_b64u)
    assert vr["deliveryHash"] == sha256_hex(canonicalize(d.expected_report)) and d.expected_report["inputManifestHash"] == spec["subjectHash"]
    types = {e["type"]: e["hash"] for e in record["entries"]}
    assert types["adp.verification_result"] == models.verification_result_hash(vr) and types["adp.provider_ack"] == ack_entry["hash"]
    assert record["chainHash"] == dealrecord.chain_hash(record["entries"]) and deal.state == S.SETTLED
    # --- tamper evidence: any single change moves the chain hash or breaks a signature ---
    for index in range(len(record["entries"])):
        altered = [dict(e) for e in record["entries"]]; altered[index]["hash"] = sha256_hex(b"tampered")
        assert dealrecord.chain_hash(altered) != record["chainHash"]
    with pytest.raises(AlreadySettled):
        again, dh2 = d.verification(d.expected_report, nonce="second")
        engine.evaluate(spec=spec, issuer_pubkey_b64u=insurer.public_key_b64u, vr=again, bound_acceptance_spec_hash=d.spec_hash, actual_delivery_hash=dh2)


# ------------------------------------------------------------------ language-neutral vectors shared with the TypeScript suite

VECTORS = json.loads((Path(__file__).resolve().parent / "data" / "t3-payment-free-vectors.json").read_text(encoding="utf-8"))
ERROR_CODES = {"InvalidSignature": "INVALID_SIGNATURE", "AcceptanceSpecMismatch": "ACCEPTANCE_SPEC_MISMATCH", "DeliveryHashMismatch": "DELIVERY_HASH_MISMATCH",
               "UnauthorizedVerifier": "UNAUTHORIZED_VERIFIER", "VerificationExpired": "VERIFICATION_EXPIRED", "AlreadySettled": "ALREADY_SETTLED"}


@pytest.mark.parametrize("case", VECTORS["settlementCases"], ids=lambda c: c["id"])
def test_t3_vectors_settlement(case):
    engine = settlement.SettlementEngine()
    for st in case["steps"]:
        try:
            result = engine.evaluate(spec=st["spec"], issuer_pubkey_b64u=st["issuerPubKey"], vr=st["vr"], bound_acceptance_spec_hash=st["boundSpecHash"],
                                     actual_delivery_hash=st["actualDeliveryHash"], require_provider_ack=st["requireProviderAck"], evidence_policy=st["evidencePolicy"])
            observed = {"decision": result.decision.value, "reason": result.reason}
        except ValueError as exc:
            observed = {"error": "NONCE_REPLAY"} if "replay" in str(exc) else {"error": "VALUE_ERROR: " + str(exc)}
        except Exception as exc:
            observed = {"error": ERROR_CODES.get(type(exc).__name__, type(exc).__name__)}
        expect = st["expect"]
        if "error" in expect:
            assert observed.get("error") == expect["error"], (case["id"], observed)
        else:
            assert observed.get("decision") == expect["decision"], (case["id"], observed)
            if "reasonPrefix" in expect:
                assert observed["reason"].startswith(expect["reasonPrefix"]), (case["id"], observed)
        if observed.get("decision") == "ALLOWED" and st["consumeIfAllowed"]:
            engine.mark_consumed(st["vr"]["dealId"], st["vr"]["acceptanceSpecHash"])


@pytest.mark.parametrize("case", VECTORS["dealRecordCases"], ids=lambda c: c["id"])
def test_t3_vectors_dealrecord(case):
    try:
        record = dealrecord.build_deal_record(deal_id=DEAL_ID, entries=case["entries"], outcome=case["outcome"], proof_policy="legacy-unchecked")   # pure structure / chainHash vectors
        observed = {"ok": True, "chainHash": record["chainHash"]}
    except dealrecord.DuplicateEntryType:
        observed = {"error": "DUPLICATE_ENTRY_TYPE"}
    except CanonicalizationError:
        observed = {"error": "INVALID_ENTRY_HASH"}
    except dealrecord.DealRecordError as exc:
        observed = {"error": "INVALID_OUTCOME" if "outcome" in str(exc) else "MISSING_REQUIRED"}
    assert observed == case["expect"], case["id"]
