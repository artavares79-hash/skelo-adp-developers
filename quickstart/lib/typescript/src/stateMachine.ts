import { AdpState } from "./types";
import { allowedDecisionInfo } from "./settlement";

/** §8 — minimal, economically relevant state machine. SETTLED/REJECTED are terminal. */
const ALLOWED_TRANSITIONS: Record<AdpState, AdpState[]> = {
  CREATED: ["ACCEPTANCE_LOCKED"],
  ACCEPTANCE_LOCKED: ["DELIVERED", "REJECTED"],
  DELIVERED: ["VERIFIED_PASS", "VERIFIED_FAIL", "REJECTED"],
  VERIFIED_PASS: ["SETTLED"],
  VERIFIED_FAIL: ["REJECTED"],
  SETTLED: [],
  REJECTED: [],
};

export class InvalidStateTransitionError extends Error {
  constructor(from: AdpState, to: AdpState) {
    super(`Illegal ADP state transition: ${from} -> ${to}`);
    this.name = "InvalidStateTransitionError";
  }
}

export class DealStateMachine {
  private state: AdpState = "CREATED";
  constructor(private readonly dealId?: string) {}

  get current(): AdpState {
    return this.state;
  }

  /** SETTLED additionally requires the ALLOWED decision object returned by evaluateSettlement() (hardening F4): the ledger must have
   *  consumed that release, and - when this machine knows its dealId - the decision must belong to this deal. */
  transitionTo(next: AdpState, settlementDecision?: unknown): void {
    if (!ALLOWED_TRANSITIONS[this.state].includes(next)) {
      throw new InvalidStateTransitionError(this.state, next);
    }
    if (next === "SETTLED") {
      const info = allowedDecisionInfo(settlementDecision);
      if (!info || !info.ledger.isSettled(info.dealId, info.specHash) || (this.dealId !== undefined && info.dealId !== this.dealId)) {
        throw new Error("SETTLED requires the ALLOWED decision of evaluateSettlement() for this deal (hardening F4)");
      }
    }
    this.state = next;
  }
}
