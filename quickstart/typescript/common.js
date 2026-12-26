// Shared setup for the Node.js / TypeScript quickstart. Loads the vendored ADP v0.1.2 TypeScript reference implementation (lib/typescript/dist, compiled
// from lib/typescript/src - no build step, no npm install, no third-party package: only Node's built-in crypto). Nothing here uses the network.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");

const ROOT = path.resolve(__dirname, "..");
// Default: the copy vendored in lib/ (works with nothing installed). ADP_QUICKSTART_LIB=installed uses `npm install agent-deal-protocol` instead; the code is identical.
const LIB_MODE = process.env.ADP_QUICKSTART_LIB || "vendored";
if (LIB_MODE !== "vendored" && LIB_MODE !== "installed") throw new Error("ADP_QUICKSTART_LIB must be 'vendored' (default) or 'installed'");
const adp = LIB_MODE === "installed" ? require("agent-deal-protocol") : require(path.join(ROOT, "lib", "typescript", "dist", "src", "index.js"));

const readJson = (file) => JSON.parse(fs.readFileSync(file, "utf8"));
const writeJson = (file, value) => fs.writeFileSync(file, JSON.stringify(value, null, 2) + "\n", "utf8");
const utc = (date) => date.toISOString().replace(/\.\d{3}Z$/, "Z");
const objectHash = (value) => adp.deliveryHashOf(value);            // SHA-256 over RFC 8785 canonical JSON (same as Python's object_hash)

// An Ed25519 key pair: Node generates it, ADP's signObject wants the 32-byte seed (hex) and the public key (base64url).
function newKey(kid) {
  const { privateKey } = crypto.generateKeyPairSync("ed25519");
  const jwk = privateKey.export({ format: "jwk" });
  return { kid, seedHex: Buffer.from(jwk.d, "base64url").toString("hex"), publicKey: jwk.x };
}
const signObject = (obj, key) => adp.signObject(obj, key.kid, key.seedHex, key.publicKey);
// Signature over an arbitrary JSON statement (not an ADP object): Ed25519 over its canonical bytes - exactly what Python's sign_object does.
const signStatement = (obj, key) => ({ alg: "EdDSA", kid: key.kid, sig: adp.ed25519Sign(adp.ed25519PrivateKeyFromSeed(key.seedHex, key.publicKey), adp.canonicalBytes(obj)) });
const verifyStatement = (obj, signature, publicKey) => signature && signature.alg === "EdDSA" && adp.ed25519Verify(publicKey, adp.canonicalBytes(obj), signature.sig);

// The agreed job: normalise invoice lines (sort by SKU) and total them. INTEGERS ONLY (ADP's canonical JSON rejects floats; use cents or strings).
const TASK_INPUT = { lines: [{ sku: "B-200", qty: 3, unitCents: 1250 }, { sku: "A-100", qty: 2, unitCents: 4999 }, { sku: "C-300", qty: 1, unitCents: 15000 }] };
function solve(input) {
  const lines = [...input.lines].sort((a, b) => (a.sku < b.sku ? -1 : a.sku > b.sku ? 1 : 0));
  return { lines, totalCents: lines.reduce((sum, l) => sum + l.qty * l.unitCents, 0) };
}

module.exports = { adp, fs, path, ROOT, readJson, writeJson, utc, objectHash, newKey, signObject, signStatement, verifyStatement, TASK_INPUT, solve, crypto };
