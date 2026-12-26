import { createHash } from "node:crypto";
import { DealRecord, DealRecordEntry, VerificationResult } from "./types";
import { verificationResultHash, verifyAgainstEmbeddedKey } from "./objects";

export class InvalidDealRecordError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "InvalidDealRecordError";
  }
}

/** §13.10 point 1 — ascending sort by `type`, Unicode code point comparison. */
function compareByCodePoint(a: string, b: string): number {
  const ai = Array.from(a);
  const bi = Array.from(b);
  const len = Math.min(ai.length, bi.length);
  for (let i = 0; i < len; i++) {
    const ca = ai[i].codePointAt(0)!;
    const cb = bi[i].codePointAt(0)!;
    if (ca !== cb) return ca - cb;
  }
  return ai.length - bi.length;
}

/**
 * §13.10 point 1a — `entries[]` MUST contain at most one entry per `type`.
 * A duplicate `type` makes the whole DealRecord invalid; chainHash MUST NOT
 * be computed (error class equivalent to `DUPLICATE_ENTRY_TYPE`, N10).
 */
function assertUniqueTypes(entries: DealRecordEntry[]): void {
  const seen = new Set<string>();
  for (const e of entries) {
    if (seen.has(e.type)) {
      throw new InvalidDealRecordError(
        `DUPLICATE_ENTRY_TYPE: entries[] contains more than one entry of type "${e.type}"`
      );
    }
    seen.add(e.type);
  }
}

/**
 * §13.10 point 2 — chainHash = fold(SHA-256, entries, seed=SHA-256("")):
 *   acc0 = SHA-256(b"")
 *   acc_i = SHA-256(acc_(i-1) || bytes.fromhex(entries[i].hash))
 *   chainHash = acc_n (hex)
 * Entries are sorted ascending by `type` (Unicode code point comparison,
 * §13.10 point 1) before folding, and duplicate types are rejected first
 * (§13.10 point 1a / N10) so the fold is unambiguous.
 */
export function computeChainHash(entries: DealRecordEntry[]): string {
  assertUniqueTypes(entries);
  const sorted = [...entries].sort((a, b) => compareByCodePoint(a.type, b.type));
  let acc = createHash("sha256").update(Buffer.alloc(0)).digest();
  for (const entry of sorted) {
    const hashBytes = Buffer.from(entry.hash, "hex");
    acc = createHash("sha256").update(Buffer.concat([acc, hashBytes])).digest();
  }
  return acc.toString("hex");
}

export function sortedEntryTypes(entries: DealRecordEntry[]): string[] {
  assertUniqueTypes(entries);
  return [...entries].sort((a, b) => compareByCodePoint(a.type, b.type)).map((e) => e.type);
}

// ---------------------------------------------------------------- v0.1.2 (P2): builder with the same required-entry rules as the Python reference

/** v0.1.1 constant, kept for importers. */
export const REQUIRED_ENTRY_TYPE_PREFIXES = ["adp.acceptance_spec", "adp.verification_result", "ap2.", "a2a.artifact"] as const;

/** v0.1.2: the owner-authorization entry is satisfied by an AP2 mandate reference OR by the payment-neutral `adp.owner_authorization`.
 *  Each group needs at least one matching entry type. Nothing else changes: same chainHash, same outcomes, existing records stay valid. */
export const REQUIRED_ENTRY_GROUPS: ReadonlyArray<readonly string[]> = [
  ["adp.acceptance_spec"],
  ["adp.verification_result"],
  ["ap2.", "adp.owner_authorization"],
  ["a2a.artifact"],
];

export interface SettledProof {
  /** The signed PASS VerificationResult whose hash is the `adp.verification_result` entry. */
  verificationResult: VerificationResult;
  /** The verifier key designated in the AcceptanceSpec (verifierAuthorization.verifierPubKey). */
  verifierPubKey: string;
}

/** Hardening F4: outcome SETTLED is a claim about a PASS; it needs the actual, correctly signed PASS result of THIS deal.
 *  proofPolicy "legacy-unchecked" exists only for structure / chainHash vectors and for migrating old callers. */
export function buildDealRecord(dealId: string, entries: DealRecordEntry[], outcome: string, proof?: SettledProof, proofPolicy: "strict" | "legacy-unchecked" = "strict"): DealRecord {
  if (outcome !== "SETTLED" && outcome !== "REJECTED") {
    throw new InvalidDealRecordError(`INVALID_OUTCOME: unsupported outcome ${JSON.stringify(outcome)}`);
  }
  if (proofPolicy === "strict" && outcome === "SETTLED") {
    if (!proof) throw new InvalidDealRecordError("SETTLED_PROOF_REQUIRED: outcome SETTLED requires the signed PASS VerificationResult");
    const vr = proof.verificationResult;
    if (vr.result !== "PASS" || vr.dealId !== dealId) throw new InvalidDealRecordError("SETTLED_PROOF_INVALID: needs a PASS VerificationResult of this deal");
    try {
      verifyAgainstEmbeddedKey(vr as unknown as Record<string, unknown> & { signature: typeof vr.signature }, proof.verifierPubKey);
    } catch {
      throw new InvalidDealRecordError("SETTLED_PROOF_INVALID: the VerificationResult does not verify against the verifier key");
    }
    const found = entries.filter((e) => e.type === "adp.verification_result");
    if (found.length !== 1 || found[0].hash !== verificationResultHash(vr)) {
      throw new InvalidDealRecordError("SETTLED_PROOF_INVALID: the adp.verification_result entry is not the hash of the PASS result presented");
    }
  } else if (proofPolicy !== "strict" && proofPolicy !== "legacy-unchecked") {
    throw new Error(`unknown proofPolicy ${String(proofPolicy)}`);
  }
  assertUniqueTypes(entries);
  const types = entries.map((e) => e.type);
  const missing = REQUIRED_ENTRY_GROUPS.filter((group) => !types.some((t) => group.some((p) => t.startsWith(p)))).map((g) => g.join(" or "));
  if (missing.length) {
    throw new InvalidDealRecordError(`MISSING_REQUIRED: DealRecord missing required entry type(s) matching: ${missing.join("; ")}`);
  }
  for (const e of entries) {
    if (typeof e.hash !== "string" || !/^(?:[0-9a-fA-F]{2})+$/.test(e.hash)) {
      throw new InvalidDealRecordError(`INVALID_ENTRY_HASH: entry hash is not valid hex: ${JSON.stringify(e.hash)}`);
    }
  }
  const sorted = [...entries].sort((a, b) => compareByCodePoint(a.type, b.type));
  return { recordVersion: "adp-record/0.1", dealId, entries: sorted, chainHash: computeChainHash(entries), outcome };
}
