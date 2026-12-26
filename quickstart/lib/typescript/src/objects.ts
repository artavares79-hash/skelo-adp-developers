import { canonicalBytes, withoutKeys } from "./canonical";
import { sha256Hex, ed25519Sign, ed25519Verify, ed25519PrivateKeyFromSeed } from "./crypto";
import { AdpError } from "./errors";
import { AcceptanceSpec, VerificationResult, Signature } from "./types";
import { KeyResolver } from "./keyResolver";

/** §6 point 2 — signature (and providerAck) MUST be excluded before canonicalization. */
function signingInputBytes(obj: Record<string, unknown>): Buffer {
  return canonicalBytes(withoutKeys(obj, ["signature", "providerAck"]));
}

/** acceptanceSpecHash = SHA-256(JCS(AcceptanceSpec without signature)) — §3.5 point 2, §6. */
export function acceptanceSpecHash(spec: AcceptanceSpec): string {
  return sha256Hex(signingInputBytes(spec as unknown as Record<string, unknown>));
}

/** verificationResultHash = SHA-256(JCS(VerificationResult without signature)) — §4.4 point 1 analogue. */
export function verificationResultHash(vr: VerificationResult): string {
  return sha256Hex(signingInputBytes(vr as unknown as Record<string, unknown>));
}

/** SHA-256(JCS(value)) for arbitrary foreign payload (e.g. Delivery content) — §3.3 / §13.5. */
export function deliveryHashOf(deliveryContent: unknown): string {
  return sha256Hex(canonicalBytes(deliveryContent));
}

/** Signs an ADP object (issuer/providerAck/verifier signing) — §7.2. */
export function signObject(
  obj: Record<string, unknown>,
  kid: string,
  privateKeySeedHex: string,
  publicKeyB64url: string
): Signature {
  const priv = ed25519PrivateKeyFromSeed(privateKeySeedHex, publicKeyB64url);
  const bytes = signingInputBytes(obj);
  const sig = ed25519Sign(priv, bytes);
  return { alg: "EdDSA", kid, sig };
}

/**
 * Verifies an ADP object's signature. §7.3 point 3: if `kid` cannot be
 * resolved to exactly one trusted key, treat this exactly like an invalid
 * signature — throws AdpError("INVALID_SIGNATURE"), never a distinct code.
 */
export function verifyObjectSignature(
  obj: Record<string, unknown> & { signature: Signature },
  resolver: KeyResolver
): void {
  const pub = resolver.resolve(obj.signature.kid);
  if (pub === undefined) {
    throw new AdpError("INVALID_SIGNATURE", `kid ${obj.signature.kid} could not be resolved`);
  }
  const bytes = signingInputBytes(obj);
  const ok = ed25519Verify(pub, bytes, obj.signature.sig);
  if (!ok) {
    throw new AdpError("INVALID_SIGNATURE", "Ed25519 signature does not verify");
  }
}

/**
 * Verifies a VerificationResult's signature directly against the verifier
 * public key embedded in the referenced AcceptanceSpec (designated-key mode,
 * §3.4) — this is the path used once §4.5's identity check has already
 * passed, so no external kid resolution is needed for this particular check.
 */
export function verifyAgainstEmbeddedKey(
  obj: Record<string, unknown> & { signature: Signature },
  pubKeyB64url: string
): void {
  const bytes = signingInputBytes(obj);
  const ok = ed25519Verify(pubKeyB64url, bytes, obj.signature.sig);
  if (!ok) {
    throw new AdpError("INVALID_SIGNATURE", "Ed25519 signature does not verify against designated verifier key");
  }
}

// ---------------------------------------------------------------- v0.1.2: providerAck (§3.6) and evidence requirements (§4.7)

const HEX64 = /^[0-9a-f]{64}$/;

/** Returns a copy of `spec` carrying providerAck = {kid, sig}: the provider's signature over exactly the body the issuer signed
 *  (spec without signature/providerAck). Adding the ack does not change acceptanceSpecHash (§6). */
export function signProviderAck(
  spec: AcceptanceSpec,
  kid: string,
  privateKeySeedHex: string,
  publicKeyB64url: string
): AcceptanceSpec {
  const sig = signObject(spec as unknown as Record<string, unknown>, kid, privateKeySeedHex, publicKeyB64url);
  return { ...spec, providerAck: { kid: sig.kid, sig: sig.sig } };
}

/** True only if `spec` carries a well-formed providerAck whose signature verifies over the spec body against `providerPubKeyB64url`.
 *  The key is an external input (§7.3). An ack made over any other body (a different agreement) fails. */
export function verifyProviderAck(spec: AcceptanceSpec, providerPubKeyB64url: string): boolean {
  const ack = spec.providerAck as unknown;
  if (typeof ack !== "object" || ack === null) return false;
  const { kid, sig } = ack as Record<string, unknown>;
  if (typeof kid !== "string" || typeof sig !== "string") return false;
  return ed25519Verify(providerPubKeyB64url, signingInputBytes(spec as unknown as Record<string, unknown>), sig);
}

/** Spec §4.7 — null if satisfied, else the reason. Same rules as the Python reference (`check_evidence_requirements`):
 *  every required type is covered; sandboxed-test-suite additionally requires `test-execution-log-hash`; every entry is {type, hash: 64 lowercase hex};
 *  a `delivery-hash` entry equals vr.deliveryHash. Extra well-formed entries are allowed. */
export function checkEvidenceRequirements(spec: AcceptanceSpec, vr: VerificationResult): string | null {
  const refs = vr.evidenceRefs as unknown;
  if (!Array.isArray(refs)) return "evidenceRefs is not a list";
  for (let i = 0; i < refs.length; i++) {
    const ref = refs[i] as Record<string, unknown> | null;
    const ok = typeof ref === "object" && ref !== null && typeof ref.type === "string" && ref.type !== "" && typeof ref.hash === "string" && HEX64.test(ref.hash);
    if (!ok) return `evidenceRefs[${i}] is not a well-formed {type, hash} entry (hash must be 64 lowercase hex)`;
    if (ref!.type === "delivery-hash" && ref!.hash !== vr.deliveryHash) return `evidenceRefs[${i}] of type delivery-hash does not equal VerificationResult.deliveryHash`;
  }
  const required = [...(spec.evidenceRequirements ?? [])];
  if (spec.verificationMethod?.type === "sandboxed-test-suite" && !required.includes("test-execution-log-hash")) required.push("test-execution-log-hash");
  const present = new Set((refs as Array<{ type: string }>).map((r) => r.type));
  const missing = required.filter((t) => !present.has(t));
  return missing.length ? "required evidence type(s) not provided: " + missing.join(", ") : null;
}

export const EVIDENCE_UNMET = "EVIDENCE_REQUIREMENTS_UNMET";
