"""Minimal deal-economic state machine, ADP-v0.1.md §8.

Only the 7 states / transitions the spec defines. A2A task states
(TASK_STATE_WORKING etc.) are intentionally NOT modeled here — §8
explicitly removes EXECUTING because it would duplicate A2A.
"""
from __future__ import annotations

import threading
from enum import Enum


class DealState(str, Enum):
    CREATED = "CREATED"
    ACCEPTANCE_LOCKED = "ACCEPTANCE_LOCKED"
    DELIVERED = "DELIVERED"
    VERIFIED_PASS = "VERIFIED_PASS"
    VERIFIED_FAIL = "VERIFIED_FAIL"
    SETTLED = "SETTLED"
    REJECTED = "REJECTED"


TERMINAL_STATES = frozenset({DealState.SETTLED, DealState.REJECTED})

# ADP-v0.1.md §8.1 transition table, encoded as an allow-list.
_ALLOWED_TRANSITIONS: dict[DealState, frozenset[DealState]] = {
    DealState.CREATED: frozenset({DealState.ACCEPTANCE_LOCKED}),
    DealState.ACCEPTANCE_LOCKED: frozenset({DealState.DELIVERED, DealState.REJECTED}),  # REJECTED: expiry before delivery
    DealState.DELIVERED: frozenset({DealState.VERIFIED_PASS, DealState.VERIFIED_FAIL, DealState.REJECTED}),  # REJECTED: expiry
    DealState.VERIFIED_PASS: frozenset({DealState.SETTLED}),
    DealState.VERIFIED_FAIL: frozenset({DealState.REJECTED}),
    DealState.SETTLED: frozenset(),
    DealState.REJECTED: frozenset(),
}


class IllegalTransition(Exception):
    pass


class Deal:
    """Tracks one deal's ADP-relevant state. Deliberately in-memory only
    (no database — §"Keine Datenbank, sofern für den Test nicht zwingend
    notwendig", not needed for the conformance tests or T1/T2 examples)."""

    def __init__(self, deal_id: str):
        self.deal_id = deal_id
        self.state = DealState.CREATED
        self.history: list[DealState] = [DealState.CREATED]
        self._lock = threading.RLock()

    def transition(self, to: DealState, *, settlement=None) -> None:
        """Atomic (per deal) state change. SETTLED is special (hardening F2/F4): it is only reachable with the sealed ALLOWED result of the
        SettlementEngine for THIS deal whose release is claimed in that engine - no caller can reach SETTLED by merely asking for it."""
        with self._lock:
            allowed = _ALLOWED_TRANSITIONS[self.state]
            if to not in allowed:
                raise IllegalTransition(
                    f"deal {self.deal_id}: {self.state.value} -> {to.value} is not an allowed transition "
                    f"(allowed: {sorted(s.value for s in allowed)})"
                )
            if to == DealState.SETTLED:
                self._require_settlement_proof(settlement)
            self.state = to
            self.history.append(to)

    def _require_settlement_proof(self, r) -> None:
        from . import settlement as _s
        if (r is None or getattr(r, "_seal", None) is not _s._SEAL or r.decision != _s.SettlementDecision.ALLOWED
                or r.deal_id != self.deal_id or r._engine is None or not r._engine.is_consumed(r.deal_id, r.spec_hash)):
            raise IllegalTransition(
                f"deal {self.deal_id}: SETTLED requires the ALLOWED SettlementResult of SettlementEngine.evaluate()/settle() for this deal "
                "with its release claimed (engine.settle(), or claim_release()/mark_consumed() before the transition)")

    def _force_settled_after_recovery(self) -> None:
        """Only for SettlementEngine.reconcile(): the durable release record says 'completed' but this process lost the state."""
        with self._lock:
            if self.state == DealState.VERIFIED_PASS:
                self.state = DealState.SETTLED
                self.history.append(DealState.SETTLED)

    @property
    def is_terminal(self) -> bool:
        return self.state in TERMINAL_STATES
