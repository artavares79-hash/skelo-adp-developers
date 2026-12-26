"""Settlement rule, ADP-v0.1.md §5. NOT a message/object — a local
check any payment adapter performs (§5.4). This module implements the
seven §5.1 conditions plus §4.6 replay protection and §5.6
double-settlement protection. It is deliberately rail-neutral: it
returns an ALLOWED/DENIED decision and a reason, and does not call any
payment rail (x402/ERC-8183 bindings are explicitly out of ADP Core,
§12, and out of scope for this implementation per the task).
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum

from . import models
from .canonical import object_hash
from .crypto import verify_object_signature
from .errors import (
    AcceptanceSpecMismatch,
    AlreadySettled,
    DeliveryHashMismatch,
    InvalidSignature,
    InvalidTimestamp,
    UnauthorizedVerifier,
    VerificationExpired,
)


class SettlementDecision(str, Enum):
    ALLOWED = "ALLOWED"
    DENIED = "DENIED"


# Hardening (white-box audit 2026-12-23, findings F1-F4). Defaults are SECURE; the weaker legacy behaviour must be asked for by name.
#   expiry_policy "wallclock"            settlement time must be <= validity.notAfter and the result timestamp may not lie in the future
#                "result-timestamp-only"  legacy v0.1.2 behaviour: only the verifier-signed timestamp is compared with the window
#   profile      "core"                  providerAck is checked when the caller supplies the provider key
#                "payment-free"          providerAck is MANDATORY (spec v0.1.2 section 3.6): evaluating without the provider key is refused
DEFAULT_EXPIRY_POLICY = "wallclock"
MAX_FUTURE_SKEW = timedelta(minutes=5)
_SEAL = object()          # only SettlementEngine can attach this to a result: Deal.transition(SETTLED) requires it


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class SettlementResult:
    decision: SettlementDecision
    reason: str
    deal_id: str = ""
    spec_hash: str = ""
    _seal: object = field(default=None, repr=False, compare=False)
    _engine: object = field(default=None, repr=False, compare=False)


class SettlementEngine:
    """Holds the two pieces of local state ADP-v0.1.md requires a
    conformant participant to keep (§4.6, §5.6) — an in-memory
    replacement for whatever persistence a real deployment would use.
    No database per task instructions; this is intentionally the
    smallest possible state to satisfy the two protections."""

    def __init__(self, *, clock=None, expiry_policy: str | None = None, profile: str = "core") -> None:
        if profile not in ("core", "payment-free"):
            raise ValueError(f"unknown profile {profile!r}")
        self.expiry_policy = expiry_policy or DEFAULT_EXPIRY_POLICY
        if self.expiry_policy not in ("wallclock", "result-timestamp-only"):
            raise ValueError(f"unknown expiry_policy {self.expiry_policy!r}")
        self.profile = profile
        self._clock = clock or _utcnow
        self._lock = threading.RLock()
        self._seen_nonces: set[tuple[str, str, str]] = set()  # (dealId, verifierId, nonce)
        self._consumed: set[tuple[str, str]] = set()  # (dealId, acceptanceSpecHash)
        self._completed: set[tuple[str, str]] = set()

    # ---- §4.6 replay protection -------------------------------------------------
    def check_and_register_nonce(self, vr: dict) -> None:
        """Atomic check-and-insert (thread safe)."""
        key = (vr["dealId"], vr["verifierId"], vr["nonce"])
        with self._lock:
            if key in self._seen_nonces:
                raise ValueError(
                    f"replay detected: (dealId, verifierId, nonce)={key} already seen — "
                    "ADP-v0.1.md §4.6 requires this VerificationResult to be discarded"
                )
            self._seen_nonces.add(key)

    def nonce_seen(self, vr: dict) -> bool:
        with self._lock:
            return (vr["dealId"], vr["verifierId"], vr["nonce"]) in self._seen_nonces

    def forget_nonce(self, vr: dict) -> None:
        """Roll back a registration made by the SAME guarded operation that failed afterwards (never a public 'un-burn' for replays)."""
        with self._lock:
            self._seen_nonces.discard((vr["dealId"], vr["verifierId"], vr["nonce"]))

    # ---- §5.6 double-settlement protection ---------------------------------------
    def is_consumed(self, deal_id: str, acceptance_spec_hash: str) -> bool:
        with self._lock:
            return (deal_id, acceptance_spec_hash) in self._consumed

    def mark_consumed(self, deal_id: str, acceptance_spec_hash: str) -> None:
        """Compatible one-step form: claim (if nobody did) and complete."""
        with self._lock:
            self._consumed.add((deal_id, acceptance_spec_hash))
            self._completed.add((deal_id, acceptance_spec_hash))

    # two-phase API (same contract as PersistentSettlementEngine): claim BEFORE the side effect, complete afterwards
    def claim_release(self, deal_id: str, acceptance_spec_hash: str, claimant: str = "") -> bool:
        with self._lock:
            if (deal_id, acceptance_spec_hash) in self._consumed:
                raise AlreadySettled(f"(dealId, acceptanceSpecHash)=({deal_id}, {acceptance_spec_hash}) already claimed or settled — §5.6")
            self._consumed.add((deal_id, acceptance_spec_hash))
            return True

    def complete_release(self, deal_id: str, acceptance_spec_hash: str, outcome: str = "SETTLED") -> None:
        with self._lock:
            if (deal_id, acceptance_spec_hash) not in self._consumed:
                raise RuntimeError("no claimed release to complete for this deal")
            self._completed.add((deal_id, acceptance_spec_hash))

    def abandon_release(self, deal_id: str, acceptance_spec_hash: str, note: str = "") -> bool:
        with self._lock:
            key = (deal_id, acceptance_spec_hash)
            if key in self._consumed and key not in self._completed:
                self._consumed.discard(key)
                return True
            return False

    def release_state(self, deal_id: str, acceptance_spec_hash: str) -> str | None:
        """None | 'claimed' | 'completed' - lets a restarted process reconcile a deal with the durable release record."""
        with self._lock:
            key = (deal_id, acceptance_spec_hash)
            return None if key not in self._consumed else ("completed" if key in self._completed else "claimed")

    # ---- §5.1 the seven conditions -------------------------------------------
    def evaluate(
        self,
        *,
        spec: dict,
        issuer_pubkey_b64u: str,
        vr: dict,
        bound_acceptance_spec_hash: str,
        actual_delivery_hash: str,
        register_nonce: bool = True,
        require_provider_ack: str | None = None,
        evidence_policy: str = "strict",
        now: datetime | None = None,
    ) -> SettlementResult:
        """Evaluate ADP-v0.1.md §5.1 conditions 1-7 for one
        VerificationResult against one AcceptanceSpec. Does NOT consume
        the settlement (call `mark_consumed` only after the caller has
        actually triggered rail-side release, per §5.6) — this mirrors
        the spec's separation between "settlement is allowed" and
        "settlement was actually performed".

        Returns ALLOWED only if vr.result == PASS and all 7 conditions
        hold. Any FAIL result, or any failed condition, returns DENIED
        with the reason — per §5.2, FAIL must never accidentally allow
        capture, so this function raises exceptions for the specific,
        named ADP error conditions (so a caller integrating this into a
        larger system gets the precise error code) but never raises for
        an ordinary, valid FAIL — that is a normal DENIED outcome, not
        an error.
        """
        # Structural sanity (cheap, must hold before anything else)
        models.validate_acceptance_spec_structure(spec)
        models.validate_verification_result_structure(vr)

        # Condition 1: dealId match
        if vr["dealId"] != spec["dealId"]:
            return SettlementResult(SettlementDecision.DENIED, "dealId mismatch between AcceptanceSpec and VerificationResult")

        # AcceptanceSpec signature must be valid before we trust any of its content
        # (including verifierAuthorization, which condition 4 below relies on).
        spec_unsigned = {k: v for k, v in spec.items() if k not in ("signature", "providerAck")}
        if not verify_object_signature(spec_unsigned, spec["signature"], issuer_pubkey_b64u):
            raise InvalidSignature("AcceptanceSpec signature does not verify")

        # v0.1.2 payment-free profile (P3): when the caller supplies the provider's public key, a valid providerAck is MANDATORY.
        # Presence is not enough: the countersignature must verify over the exact body the issuer signed (so it is bound to THIS agreement),
        # it must come from a key different from the issuer's (a self-countersignature proves nothing), and the key is an external input (§7.3).
        if require_provider_ack is None and self.profile == "payment-free":
            raise InvalidSignature("payment-free profile: the provider key is required so that providerAck can be verified (spec v0.1.2 section 3.6)")
        if require_provider_ack is not None:
            if require_provider_ack == issuer_pubkey_b64u:
                raise InvalidSignature("providerAck must come from the provider key, not the issuer key")
            if "providerAck" not in spec:
                raise InvalidSignature("providerAck is required by the payment-free profile but missing")
            if not models.verify_provider_ack(spec, require_provider_ack):
                raise InvalidSignature("providerAck does not verify against the provider key for this AcceptanceSpec")

        # Condition 4: authorized verifier. ADP-v0.1.md §4.5 is explicit that this
        # is checked "unabhaengig davon, ob seine Signatur technisch gueltig ist" —
        # i.e. a plain identity comparison, performed BEFORE the VerificationResult's
        # own signature is verified (a mismatched verifierId is rejected on identity
        # grounds alone, without needing to touch its signature at all).
        models.check_verifier_authorized(spec, vr)

        # Condition 5 (continued): VerificationResult signature, verified against the
        # single key that AcceptanceSpec.verifierAuthorization designates (v0.1's
        # only mode, "designated-key", embeds the key directly — see §3.4).
        vr_unsigned = {k: v for k, v in vr.items() if k != "signature"}
        verifier_pubkey_b64u = spec["verifierAuthorization"]["verifierPubKey"]
        if not verify_object_signature(vr_unsigned, vr["signature"], verifier_pubkey_b64u):
            raise InvalidSignature("VerificationResult signature does not verify")

        # Condition 2: valid AcceptanceSpec whose hash matches the mandate-bound hash
        models.check_acceptance_spec_binding(bound_acceptance_spec_hash, vr)
        if object_hash(spec_unsigned) != bound_acceptance_spec_hash:
            raise AcceptanceSpecMismatch(
                "the AcceptanceSpec object's own hash does not match the mandate-bound "
                "acceptanceSpecHash — the spec presented is not the one that was locked"
            )

        # Condition 3: delivery binding — the deliveryHash referenced by the
        # VerificationResult must correspond to the actually-received delivery.
        if vr["deliveryHash"] != actual_delivery_hash:
            raise DeliveryHashMismatch(
                f"VerificationResult.deliveryHash={vr['deliveryHash']!r} != actual delivery hash={actual_delivery_hash!r}"
            )

        # Condition 6: within validity window (fails closed on naive / unparseable timestamps, see models._parse_rfc3339)
        models.check_within_validity(spec, vr)
        if self.expiry_policy == "wallclock":
            # F1: the verifier-signed timestamp alone is not enough - an expired deal must not release value just because the verifier
            # (or an attacker who controls the verifier's clock) wrote an in-window time. Settlement happens NOW.
            at = now if now is not None else self._clock()
            if at.tzinfo is None or at.utcoffset() is None:
                raise InvalidTimestamp("settlement clock 'now' must be timezone-aware")
            if at > models._parse_rfc3339(spec["validity"]["notAfter"]):
                raise VerificationExpired(f"settlement attempted at {at.isoformat()} after validity.notAfter {spec['validity']['notAfter']} (§5.1(6))")
            if models._parse_rfc3339(vr["timestamp"]) > at + MAX_FUTURE_SKEW:
                raise InvalidTimestamp(f"VerificationResult.timestamp {vr['timestamp']!r} lies in the future (now={at.isoformat()})")

        # v0.1.2 (P0): spec §4.7 is a MUST. A result that does not cover the required evidence can never release anything, and is checked
        # BEFORE the nonce is registered so a malformed result does not burn a nonce. "legacy-unchecked" exists only for migrating old callers.
        if evidence_policy == "strict":
            unmet = models.check_evidence_requirements(spec, vr)
            if unmet:
                return SettlementResult(SettlementDecision.DENIED, f"{models.EVIDENCE_UNMET}: {unmet} (§4.7)")
        elif evidence_policy != "legacy-unchecked":
            raise ValueError(f"unknown evidence_policy {evidence_policy!r}")

        # F3: nothing below this line may burn state before the decision is FINAL. A replay is detected without registering (so the typed
        # replay/settled errors keep their order); the nonce is registered atomically only when the outcome is ALLOWED or a valid FAIL.
        if register_nonce and self.nonce_seen(vr):
            raise ValueError(
                f"replay detected: (dealId, verifierId, nonce)={(vr['dealId'], vr['verifierId'], vr['nonce'])} already seen — "
                "ADP-v0.1.md §4.6 requires this VerificationResult to be discarded"
            )

        # Condition 7: not already consumed
        if self.is_consumed(vr["dealId"], vr["acceptanceSpecHash"]):
            raise AlreadySettled(
                f"(dealId, acceptanceSpecHash)=({vr['dealId']}, {vr['acceptanceSpecHash']}) already settled — §5.6"
            )

        if register_nonce:
            self.check_and_register_nonce(vr)      # atomic; a concurrent duplicate loses here with the replay error

        # All 7 conditions hold. §5.2: FAIL must NEVER allow settlement, checked last
        # so that a FAIL result still goes through full structural/crypto validation
        # (a forged/invalid FAIL is still rejected as an error, not silently DENIED).
        if vr["result"] == "FAIL":
            return SettlementResult(SettlementDecision.DENIED, "VerificationResult.result == FAIL (§5.2: settlement forbidden)")

        return SettlementResult(SettlementDecision.ALLOWED, "all §5.1 conditions (1-7) satisfied, result == PASS",
                                deal_id=vr["dealId"], spec_hash=vr["acceptanceSpecHash"], _seal=_SEAL, _engine=self)

    # ---- F2/F3/F4: the ONE guarded path to SETTLED ---------------------------------------------------------------------------------------
    def settle(self, deal, **evaluate_kwargs) -> SettlementResult:
        """evaluate + exclusive claim + nonce + state transition as one guarded step. Everything that is reserved is rolled back when a later
        step fails, so a failed attempt can never leave a deal blocked; a crash mid-way leaves the claim IN DOUBT (persistent engine) and the
        deal is refused for everybody until an operator decides (`abandon_release`). SETTLED is unreachable without an ALLOWED decision."""
        from .state_machine import DealState, IllegalTransition
        vr = evaluate_kwargs["vr"]
        if deal.state != DealState.VERIFIED_PASS:
            raise IllegalTransition(f"deal {deal.deal_id} is {deal.state.value}, settlement requires VERIFIED_PASS")
        if vr.get("dealId") != deal.deal_id:
            raise IllegalTransition(f"VerificationResult.dealId {vr.get('dealId')!r} is not deal {deal.deal_id!r}")
        evaluate_kwargs["register_nonce"] = False
        res = self.evaluate(**evaluate_kwargs)
        if res.decision != SettlementDecision.ALLOWED:
            return res
        if self.nonce_seen(vr):
            raise ValueError(f"replay detected: (dealId, verifierId, nonce)={(vr['dealId'], vr['verifierId'], vr['nonce'])} already seen — §4.6")
        self.claim_release(res.deal_id, res.spec_hash)                       # exclusive: the loser of a race gets AlreadySettled
        registered = False
        try:
            self.check_and_register_nonce(vr)                                # atomic; a concurrent replay loses here
            registered = True
            deal.transition(DealState.SETTLED, settlement=res)
        except BaseException:
            if registered:
                self.forget_nonce(vr)
            self.abandon_release(res.deal_id, res.spec_hash, "settle() rolled back")
            raise
        self.complete_release(res.deal_id, res.spec_hash)
        return res

    def reconcile(self, deal, acceptance_spec_hash: str) -> str:
        """After a restart: compare a deal with the (durable) release record. Returns 'SETTLED' (record completed, deal brought forward),
        'IN_DOUBT' (claimed but never completed: needs an operator decision), or 'OPEN' (nothing was claimed)."""
        from .state_machine import DealState
        st = self.release_state(deal.deal_id, acceptance_spec_hash)
        if st == "completed":
            if deal.state == DealState.VERIFIED_PASS:
                deal._force_settled_after_recovery()
            return "SETTLED" if deal.state == DealState.SETTLED else "IN_DOUBT"
        return "IN_DOUBT" if st == "claimed" else "OPEN"
