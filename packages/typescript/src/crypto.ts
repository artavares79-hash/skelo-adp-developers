import { createHash, createPublicKey, createPrivateKey, sign as nodeSign, verify as nodeVerify, KeyObject } from "node:crypto";

/** SHA-256 over raw bytes, output as lowercase hex — §6 point 3 of ADP-v0.1.1. */
export function sha256Hex(data: Buffer): string {
  return createHash("sha256").update(data).digest("hex");
}

function base64url(buf: Buffer): string {
  return buf.toString("base64url");
}

function fromBase64url(s: string): Buffer {
  return Buffer.from(s, "base64url");
}

/** Builds a Node KeyObject for an Ed25519 public key from raw 32-byte base64url encoding. */
export function ed25519PublicKeyFromBase64url(pubB64url: string): KeyObject {
  return createPublicKey({
    key: { kty: "OKP", crv: "Ed25519", x: pubB64url },
    format: "jwk",
  });
}

/** Builds a Node KeyObject for an Ed25519 private key from raw 32-byte seed + derived public key. */
export function ed25519PrivateKeyFromSeed(seedHex: string, pubB64url: string): KeyObject {
  const d = base64url(Buffer.from(seedHex, "hex"));
  return createPrivateKey({
    key: { kty: "OKP", crv: "Ed25519", d, x: pubB64url },
    format: "jwk",
  });
}

/** Ed25519_Sign(privateKey, data) — RFC 8032. Returns base64url, unpadded (already default with base64url). */
export function ed25519Sign(privateKey: KeyObject, data: Buffer): string {
  const sig = nodeSign(null, data, privateKey);
  return base64url(sig);
}

/** Ed25519 signature verification against raw base64url public key bytes. */
export function ed25519Verify(pubB64url: string, data: Buffer, sigB64url: string): boolean {
  try {
    const pub = ed25519PublicKeyFromBase64url(pubB64url);
    return nodeVerify(null, data, pub, fromBase64url(sigB64url));
  } catch {
    return false;
  }
}
