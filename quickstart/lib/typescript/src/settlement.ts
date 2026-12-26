import { AdpError } from "./errors";
import { AcceptanceSpec, VerificationResult } from "./types";
import { acceptanceSpecHash, checkEvidenceRequirements, EVIDENCE_UNMET, verifyAgainstEmbeddedKey, verifyObjectSignature, verifyProviderAck } from "./objects";
import { KeyResolver } from "./keyResolver";

/** Not one of the nine §9 ADP error codes — the spec (§4.6) mandates discarding
 *  a replayed nonce but assigns it no dedicated error code, unlike DEAL_ID_COLLISION
 *  or ALREADY_SETTLED. Kept as a distinct class so callers can still tell it apart. */
export class NonceReplayError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "NonceReplayError";
  }
}

export type SettlementDecision =
  | { decision: "ALLOWED" }
  | { decision: "DENIED"; reason: string };

/** Hardening F2/F4: every ALLOWED decision is remembered here (never a property that a caller could copy or forge); DealStateMachine
 *  only accepts SETTLED together with such a decision for ITS deal whose release the ledger has consumed. */
const ISSUED_ALLOWED = new WeakMap<object, { dealId: string; specHash: string; ledger: AdpLedger }>();
export function allowedDecisionInfo(d: unknown): { dealId: string; specHash: string; ledger: AdpLedger } | undefined {
  return typeof d === "object" && d !== null ? ISSUED_ALLOWED.get(d) : undefined;
}

/** Strict RFC 3339 (hardening F2): a timestamp WITHOUT a zone designator is ambiguous (Date.parse would read it as local time) and is refused. */
const RFC3339 = /^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(\.\d+)?([Zz]|[+-]\d{2}:\d{2})$/;
export function parseRfc3339(value: unknown, what = "timestamp"): number {
  if (typeof value !== "string" || !RFC3339.test(value)) {
    throw new AdpError("VERIFICATION_EXPIRED", `${what} ${JSON.stringify(value)} is not RFC 3339 with an explicit timezone (Z or offset)`);
  }
  const t = Date.parse(value);
  if (Number.isNaN(t)) throw new AdpError("VERIFICATION_EXPIRED", `${what} ${JSON.stringify(value)} is not a valid instant`);
  return t;
}

/** Results stamped further than this in the future (relative to settlement time) are refused. */
export const MAX_FUTURE_SKEW_MS = 5 * 60 * 1000;

/**
 * Per-adapter local state required by §2.3 (dealId binding / collision),
 * §4.6 (nonce replay) and §5.6 (double-settlement). ADP explicitly does not
 * require a central registry — this is deliberately local, in-process state.
 */
export class AdpLedger {
  /** dealId -> bound (requesterKeyId, providerKeyId, acceptanceSpecHash) tuple, §2.3. */
  private readonly dealBindings = new Map<string, string>();
  /** `${dealId}\u0000${verifierId}` -> Set of seen nonces, §4.6. */
  private readonly seenNonces = new Map<string, Set<string>>();
  /** `${dealId}\u0000${acceptanceSpecHash}` -> consumed, §5.6. */
  private readonly consumedSettlements = new Set<string>();

  /** §2.3 — binds dealId to (parties, acceptanceSpecHash) on first sight; rejects
   *  a later, differing binding with DEAL_ID_COLLISION. */
  bindDealId(dealId: string, requesterKeyId: string, providerKeyId: string, specHash: string): void {
    const tripleKey = `${requesterKeyId}\u0000${providerKeyId}\u0000${specHash}`;
    const existing = this.dealBindings.get(dealId);
    if (existing !== undefined && existing !== tripleKey) {
      throw new AdpError("DEAL_ID_COLLISION", `dealId ${dealId} already bound to a different tuple`);
    }
    this.dealBindings.set(dealId, tripleKey);
  }

  /** §4.6 — nonce MUST be unique per (dealId, verifierId); a repeat is discarded. */
  checkAndRecordNonce(dealId: string, verifierId: string, nonce: string): void {
    const key = `${dealId}\u0000${verifierId}`;
    let set = this.seenNonces.get(key);
    if (!set) {
      set = new Set();
      this.seenNonces.set(key, set);
    }
    if (set.has(nonce)) {
      throw new NonceReplayError(`nonce ${nonce} already seen for (dealId=${dealId}, verifierId=${verifierId})`);
    }
    set.add(nonce);
  }

  /** §5.6 — one-time consumption per (dealId, acceptanceSpecHash). */
  isSettled(dealId: string, specHash: string): boolean {
    return this.consumedSettlements.has(`${dealId}\u0000${specHash}`);
  }

  markSettled(dealId: string, specHash: string): void {
    this.consumedSettlements.add(`${dealId}\u0000${specHash}`);
  }
}

export interface SettlementInput {
  spec: AcceptanceSpec;
  vr: VerificationResult;
  /** The acceptanceSpecHash bound into the owner mandate (AP2 constraint), §5.1(2)/§11. */
  mandateBoundAcceptanceSpecHash: string;
  /** True if `vr.deliveryHash` corresponds to an actually referenceable delivery
   *  artifact from the transport layer (§5.1 condition 3). */
  deliveryIsReferenceable: boolean;
  /** Resolves `spec.signature.kid` (the issuer key) — §7.3. Verifier key resolution
   *  is not needed here: it comes embedded in `verifierAuthorization` (designated-key). */
  issuerKeyResolver: KeyResolver;
  ledger: AdpLedger;
  /** v0.1.2 payment-free profile (P3): the provider's public key. When set, a valid providerAck is MANDATORY (presence is not enough). */
  requireProviderAck?: string;
  /** v0.1.2 (P0): "strict" (default) enforces spec §4.7; "legacy-unchecked" exists only to migrate old callers. */
  evidencePolicy?: "strict" | "legacy-unchecked";
  /** Hardening F1: "wallclock" (default) = settlement time must be <= validity.notAfter and the result may not be stamped in the future.
   *  "result-timestamp-only" is the legacy v0.1.2 behaviour and must be requested by name (fixed historical fixtures, migration). */
  expiryPolicy?: "wallclock" | "result-timestamp-only";
  /** Settlement time; defaults to the real clock. */
  now?: Date;
  /** "payment-free": the provider key (requireProviderAck) is MANDATORY. Default "core". */
  profile?: "core" | "payment-free";
}

/**
 * Evaluates the Settlement Rule, §5.1 (PASS path) / §5.2 (FAIL path). Checks
 * are ordered so that condition 4 (authorized verifier) is evaluated before
 * condition 5 (signature validity) per §4.5's mandated ordering; the
 * remaining conditions have no mandated relative order in the spec text.
 *
 * Nonce replay (§4.6) is a precondition to even considering a VerificationResult
 * and is intentionally checked by the caller via `AdpLedger.checkAndRecordNonce`
 * before calling this function, since a replayed nonce is discarded outright,
 * not merely denied settlement for one particular attempt.
 */
export function evaluateSettlement(input: SettlementInput): SettlementDecision {
  const { spec, vr, mandateBoundAcceptanceSpecHash, deliveryIsReferenceable, issuerKeyResolver, ledger } = input;
  const evidencePolicy = input.evidencePolicy ?? "strict";

  // Condition 1 — dealId agreement across spec / result / mandate binding.
  if (vr.dealId !== spec.dealId) {
    throw new AdpError("UNKNOWN_DEAL", "VerificationResult.dealId does not match AcceptanceSpec.dealId");
  }

  // Condition 2 — valid AcceptanceSpec: signature valid AND hash matches the mandate-bound hash.
  const specHash = acceptanceSpecHash(spec);
  if (specHash !== mandateBoundAcceptanceSpecHash) {
    throw new AdpError("ACCEPTANCE_SPEC_MISMATCH", "acceptanceSpecHash does not match the hash bound in the owner mandate");
  }
  verifyObjectSignature(spec as unknown as Record<string, unknown> & { signature: typeof spec.signature }, issuerKeyResolver);

  // Payment-free profile (P3): a valid providerAck is mandatory. It must verify over the exact body the issuer signed (so it is bound to THIS
  // agreement) and must come from a key different from the issuer's (a self-countersignature proves nothing).
  if (input.requireProviderAck === undefined && input.profile === "payment-free") {
    throw new AdpError("INVALID_SIGNATURE", "payment-free profile: the provider key is required so that providerAck can be verified (spec v0.1.2 section 3.6)");
  }
  if (input.requireProviderAck !== undefined) {
    if (input.requireProviderAck === issuerKeyResolver.resolve(spec.signature.kid)) {
      throw new AdpError("INVALID_SIGNATURE", "providerAck must come from the provider key, not the issuer key");
    }
    if (spec.providerAck === undefined) {
      throw new AdpError("INVALID_SIGNATURE", "providerAck is required by the payment-free profile but missing");
    }
    if (!verifyProviderAck(spec, input.requireProviderAck)) {
      throw new AdpError("INVALID_SIGNATURE", "providerAck does not verify against the provider key for this AcceptanceSpec");
    }
  }

  // vr.acceptanceSpecHash must also point at the same, mandate-bound spec.
  if (vr.acceptanceSpecHash !== mandateBoundAcceptanceSpecHash) {
    throw new AdpError("ACCEPTANCE_SPEC_MISMATCH", "VerificationResult.acceptanceSpecHash does not match the mandate-bound acceptanceSpecHash");
  }

  // Condition 3 — delivery binding.
  if (!deliveryIsReferenceable) {
    throw new AdpError("DELIVERY_HASH_MISMATCH", "VerificationResult.deliveryHash does not correspond to a referenceable delivery");
  }

  // Condition 4 — authorized verifier, MUST be checked before signature validity (§4.5).
  if (vr.verifierId !== spec.verifierAuthorization.verifierKeyId) {
    throw new AdpError("UNAUTHORIZED_VERIFIER", "VerificationResult.verifierId does not match AcceptanceSpec.verifierAuthorization.verifierKeyId");
  }

  // Condition 5 — both signatures cryptographically valid.
  verifyAgainstEmbeddedKey(
    vr as unknown as Record<string, unknown> & { signature: typeof vr.signature },
    spec.verifierAuthorization.verifierPubKey
  );

  // Condition 6 — within validity window.
  const notBefore = parseRfc3339(spec.validity.notBefore, "validity.notBefore");
  const notAfter = parseRfc3339(spec.validity.notAfter, "validity.notAfter");
  const ts = parseRfc3339(vr.timestamp, "VerificationResult.timestamp");
  if (!(notBefore <= ts && ts <= notAfter)) {
    throw new AdpError("VERIFICATION_EXPIRED", "VerificationResult.timestamp is outside AcceptanceSpec.validity");
  }
  const expiryPolicy = input.expiryPolicy ?? "wallclock";
  if (expiryPolicy === "wallclock") {
    const at = (input.now ?? new Date()).getTime();
    if (Number.isNaN(at)) throw new AdpError("VERIFICATION_EXPIRED", "settlement time is not a valid instant");
    if (at > notAfter) throw new AdpError("VERIFICATION_EXPIRED", "settlement attempted after validity.notAfter (§5.1(6))");
    if (ts > at + MAX_FUTURE_SKEW_MS) throw new AdpError("VERIFICATION_EXPIRED", "VerificationResult.timestamp lies in the future");
  } else if (expiryPolicy !== "result-timestamp-only") {
    throw new Error(`unknown expiryPolicy ${String(expiryPolicy)}`);
  }

  // P0 — spec §4.7 is a MUST: a result that does not cover the required evidence can never release anything.
  if (evidencePolicy === "strict") {
    const unmet = checkEvidenceRequirements(spec, vr);
    if (unmet !== null) return { decision: "DENIED", reason: `${EVIDENCE_UNMET}: ${unmet} (§4.7)` };
  } else if (evidencePolicy !== "legacy-unchecked") {
    throw new Error(`unknown evidencePolicy ${String(evidencePolicy)}`);
  }

  // Condition 7 — not already consumed.
  if (ledger.isSettled(vr.dealId, specHash)) {
    throw new AdpError("ALREADY_SETTLED", `dealId ${vr.dealId} / acceptanceSpecHash ${specHash} already settled`);
  }

  // §5.2 — FAIL never triggers settlement.
  if (vr.result === "FAIL") {
    return { decision: "DENIED", reason: "VerificationResult.result is FAIL" };
  }

  ledger.markSettled(vr.dealId, specHash);
  const allowed: SettlementDecision = { decision: "ALLOWED" };
  ISSUED_ALLOWED.set(allowed, { dealId: vr.dealId, specHash, ledger });
  return allowed;
}
