// Independent verification of an ADP exchange folder (Node.js twin of python/verify_independent.py - same 14 checks, same names, same report).
//
//   node typescript/verify_independent.js out/happy           # human readable
//   node typescript/verify_independent.js out/happy --json    # machine readable
//
// Uses ONLY the files in the folder (plus the vendored reference library). No private key, no contact with the parties, no network.
// In real life take public_keys.json from YOUR OWN trusted source; a bundle that vouches for its own keys only proves internal consistency.
// Exit code 0 = VALID_ACCEPTED / VALID_REJECTED, 1 = INVALID.
"use strict";
const { adp, fs, path, readJson, objectHash, verifyStatement } = require("./common");

const CHECKS = ["spec_hash_matches_record", "issuer_signature_valid", "provider_countersignature_valid", "verifier_authorized_and_signature_valid",
  "vr_binds_spec_and_delivery", "verifier_verdict_correct", "evidence_requirements_met", "check_log_hash_matches", "within_validity_window",
  "release_decision_consistent", "record_chain_hash_matches", "record_complete_and_payment_free", "authorization_signed_by_issuer", "ack_bound_in_record"];

function verify(folder) {
  const results = Object.fromEntries(CHECKS.map((n) => [n, [false, "not evaluated"]]));
  const load = (name) => { try { return readJson(path.join(folder, name)); } catch { return null; } };
  const keys = load("public_keys.json"), spec = load("02_agreement.json"), delivery = load("04_delivery.json"), log = load("05_check_log.json"), vr = load("06_verification.json");
  const record = load("08_record.json"), auth = load("00_authorization.json");
  if (!keys || !spec || !delivery || !vr) return finish(results, null, "essential files missing or unreadable");
  const check = (name, fn) => { try { const [ok, detail] = fn(); results[name] = [!!ok, detail || (ok ? "ok" : "failed")]; } catch (e) { results[name] = [false, `${e.code || e.name}: ${e.message}`]; } };

  const specHash = adp.acceptanceSpecHash(spec);
  const entries = Object.fromEntries(((record || {}).entries || []).map((e) => [e.type, e.hash]));
  const resultHash = objectHash(delivery.result);
  check("spec_hash_matches_record", () => [record !== null && specHash === entries["adp.acceptance_spec"] && entries["adp.acceptance_spec"] === vr.acceptanceSpecHash, `spec ${specHash.slice(0, 12)}`]);
  check("issuer_signature_valid", () => { adp.verifyObjectSignature(spec, new adp.StaticKeyResolver({ [keys.requester.kid]: keys.requester.publicKey })); return [spec.signature.kid === keys.requester.kid, ""]; });
  check("provider_countersignature_valid", () => [adp.verifyProviderAck(spec, keys.provider.publicKey) && spec.providerAck.kid === keys.provider.kid, ""]);
  const authz = spec.verifierAuthorization;
  check("verifier_authorized_and_signature_valid", () => { if (!(vr.verifierId === authz.verifierKeyId && authz.verifierKeyId === keys.verifier.kid)) return [false, ""]; adp.verifyAgainstEmbeddedKey(vr, authz.verifierPubKey); return [true, ""]; });
  check("vr_binds_spec_and_delivery", () => [vr.dealId === spec.dealId && spec.dealId === delivery.dealId && vr.acceptanceSpecHash === specHash && vr.deliveryHash === resultHash, ""]);
  const expectedHash = spec.acceptanceCondition.expectedHash;
  check("verifier_verdict_correct", () => [(vr.result === "PASS") === (resultHash === expectedHash), `result ${vr.result}, hashes ${resultHash === expectedHash ? "equal" : "differ"}`]);
  check("evidence_requirements_met", () => { const unmet = adp.checkEvidenceRequirements(spec, vr); return [unmet === null, unmet || ""]; });
  const ref = (vr.evidenceRefs || []).find((r) => r.type === "check-log");
  check("check_log_hash_matches", () => [!!ref && !!log && objectHash(log) === ref.hash && log.deliveryHash === vr.deliveryHash, ref ? "" : "no check-log evidence"]);
  check("within_validity_window", () => [Date.parse(spec.validity.notBefore) <= Date.parse(vr.timestamp) && Date.parse(vr.timestamp) <= Date.parse(spec.validity.notAfter), `${vr.timestamp} in [${spec.validity.notBefore}, ${spec.validity.notAfter}]`]);
  check("release_decision_consistent", () => {
    const d = adp.evaluateSettlement({ expiryPolicy: "result-timestamp-only" /* audit of a closed deal: as of the verifier's signed timestamp */, spec, vr, mandateBoundAcceptanceSpecHash: entries["adp.acceptance_spec"], deliveryIsReferenceable: vr.deliveryHash === resultHash,
      issuerKeyResolver: new adp.StaticKeyResolver({ [keys.requester.kid]: keys.requester.publicKey }), ledger: new adp.AdpLedger(), requireProviderAck: keys.provider.publicKey });
    return [(d.decision === "ALLOWED" && record.outcome === "SETTLED") || (d.decision === "DENIED" && record.outcome === "REJECTED"), `engine says ${d.decision}, record says ${record.outcome}`];
  });
  check("record_chain_hash_matches", () => [adp.computeChainHash(record.entries) === record.chainHash, ""]);
  check("record_complete_and_payment_free", () => { const rebuilt = adp.buildDealRecord(record.dealId, record.entries, record.outcome, record.outcome === "SETTLED" ? { verificationResult: vr, verifierPubKey: spec.verifierAuthorization.verifierPubKey } : undefined);
    return [adp.canonicalizeValue(rebuilt) === adp.canonicalizeValue(record) && "adp.owner_authorization" in entries && !Object.keys(entries).some((t) => /^(ap2\.|x402\.|erc8183\.)/.test(t)), ""]; });
  check("authorization_signed_by_issuer", () => [objectHash(auth.statement) === entries["adp.owner_authorization"] && auth.statement.dealId === spec.dealId && verifyStatement(auth.statement, auth.signature, keys.requester.publicKey), ""]);
  check("ack_bound_in_record", () => [objectHash(spec.providerAck) === entries["adp.provider_ack"], ""]);
  return finish(results, record, "");
}

function finish(results, record, note) {
  const failed = CHECKS.filter((n) => !results[n][0]);
  const verdict = !failed.length && record ? (record.outcome === "SETTLED" ? "VALID_ACCEPTED" : "VALID_REJECTED") : "INVALID";
  return { verdict, outcome: record ? record.outcome : null, failed, note, checks: CHECKS.map((n) => ({ name: n, ok: results[n][0], detail: results[n][1] })) };
}

const folder = process.argv.slice(2).find((a) => !a.startsWith("--"));
if (!folder) { console.error("usage: node typescript/verify_independent.js <exchange folder> [--json]"); process.exit(2); }
const report = verify(folder);
if (process.argv.includes("--json")) console.log(JSON.stringify(report, null, 2));
else {
  for (const c of report.checks) console.log((c.ok ? "PASS  " : "FAIL  ") + c.name + (c.detail && c.detail !== "ok" ? `   [${c.detail}]` : ""));
  console.log(`\nVERDICT: ${report.verdict}${report.outcome ? `  (closing record: ${report.outcome})` : ""}${report.failed.length ? `  failed: ${report.failed.join(", ")}` : ""}`);
}
process.exit(report.verdict === "INVALID" ? 1 : 0);
