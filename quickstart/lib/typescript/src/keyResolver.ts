/**
 * §7.3 — kid-based key resolution is an external interface: ADP only
 * requires that a `kid` resolve, for the verifying party, to exactly one
 * trusted Ed25519 public key. How that resolution happens (signed Agent
 * Card, JWKS, did:key/did:web, internal directory, ...) is out of scope
 * for ADP itself. This module models only the interface shape.
 */
export interface KeyResolver {
  /** Returns the base64url Ed25519 public key for `kid`, or undefined if it cannot
   *  be resolved to exactly one trusted key (unknown, ambiguous, untrusted). */
  resolve(kid: string): string | undefined;
}

/** A trivial in-memory resolver, e.g. for tests or a closed deployment directory. */
export class StaticKeyResolver implements KeyResolver {
  private readonly map: Map<string, string>;
  constructor(entries: Record<string, string>) {
    this.map = new Map(Object.entries(entries));
  }
  resolve(kid: string): string | undefined {
    return this.map.get(kid);
  }
}
