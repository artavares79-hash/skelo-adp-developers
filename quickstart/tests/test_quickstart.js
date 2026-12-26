// Node-only test suite (no Python needed):   node --test tests/test_quickstart.js
// Runs the Node.js demo in four scenarios, then manipulates a valid exchange and checks that the independent Node.js verifier notices every change.
"use strict";
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { execFileSync, spawnSync } = require("node:child_process");

const ROOT = path.resolve(__dirname, "..");
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), "adp-quickstart-node-"));
process.on("exit", () => fs.rmSync(TMP, { recursive: true, force: true }));

function demo(scenario) {
  const out = path.join(TMP, scenario);
  execFileSync("node", [path.join(ROOT, "typescript", "run_demo.js"), "--scenario", scenario, "--out", out], { stdio: "pipe" });
  return out;
}
function verify(folder) {
  const done = spawnSync("node", [path.join(ROOT, "typescript", "verify_independent.js"), folder, "--json"], { encoding: "utf8" });
  return JSON.parse(done.stdout);
}
const edit = (file, fn) => { const d = JSON.parse(fs.readFileSync(file, "utf8")); fn(d); fs.writeFileSync(file, JSON.stringify(d)); };

test("happy path is accepted and verifies", () => {
  const r = verify(demo("happy"));
  assert.deepEqual([r.verdict, r.failed], ["VALID_ACCEPTED", []]);
});
test("wrong delivery is rejected with a valid rejection record", () => {
  const r = verify(demo("reject-wrong-delivery"));
  assert.deepEqual([r.verdict, r.outcome, r.failed], ["VALID_REJECTED", "REJECTED", []]);
});
test("missing evidence blocks release", () => {
  const out = demo("missing-evidence");
  assert.equal(fs.existsSync(path.join(out, "08_record.json")), false);
  assert.ok(verify(out).failed.includes("evidence_requirements_met"));
});
test("forged countersignature stops the deal", () => {
  assert.ok(verify(demo("forged-countersignature")).failed.includes("provider_countersignature_valid"));
});

const MANIPULATIONS = {
  "changed delivery": [(d) => edit(path.join(d, "04_delivery.json"), (x) => { x.result.totalCents = 1; }), ["vr_binds_spec_and_delivery", "release_decision_consistent"]],
  "changed terms": [(d) => edit(path.join(d, "02_agreement.json"), (x) => { x.acceptanceCondition.expectedHash = "0".repeat(64); }), ["issuer_signature_valid", "provider_countersignature_valid"]],
  "verification signature corrupted": [(d) => edit(path.join(d, "06_verification.json"), (x) => { x.signature.sig = (x.signature.sig[0] === "A" ? "B" : "A") + x.signature.sig.slice(1); }), ["verifier_authorized_and_signature_valid"]],
  "verdict flipped": [(d) => edit(path.join(d, "06_verification.json"), (x) => { x.result = "FAIL"; }), ["verifier_authorized_and_signature_valid"]],
  "evidence removed": [(d) => edit(path.join(d, "06_verification.json"), (x) => { x.evidenceRefs.pop(); }), ["evidence_requirements_met"]],
  "check log deleted": [(d) => fs.unlinkSync(path.join(d, "05_check_log.json")), ["check_log_hash_matches"]],
  "record entry swapped": [(d) => edit(path.join(d, "08_record.json"), (x) => { x.entries.find((e) => e.type === "adp.acceptance_spec").hash = "f".repeat(64); }), ["record_chain_hash_matches"]],
  "record outcome flipped": [(d) => edit(path.join(d, "08_record.json"), (x) => { x.outcome = "REJECTED"; }), ["release_decision_consistent"]],
  "countersignature removed": [(d) => edit(path.join(d, "02_agreement.json"), (x) => { delete x.providerAck; }), ["provider_countersignature_valid"]],
  "authorization changed": [(d) => edit(path.join(d, "00_authorization.json"), (x) => { x.statement.scope = "other"; }), ["authorization_signed_by_issuer"]],
};
for (const [name, [mutate, mustFail]] of Object.entries(MANIPULATIONS)) {
  test(`manipulation is detected: ${name}`, () => {
    const copy = path.join(TMP, "m-" + name.replace(/\W+/g, "-"));
    fs.cpSync(demo("happy"), copy, { recursive: true });
    mutate(copy);
    const r = verify(copy);
    assert.equal(r.verdict, "INVALID");
    for (const check of mustFail) assert.ok(r.failed.includes(check), `${check} should fail, failed=${r.failed}`);
  });
}
test("replay is refused by the reference engine (same result twice; consumed deal)", () => {
  const { adp } = require(path.join(ROOT, "typescript", "common.js"));
  const out = demo("happy");
  const keys = JSON.parse(fs.readFileSync(path.join(out, "public_keys.json"), "utf8"));
  const spec = JSON.parse(fs.readFileSync(path.join(out, "02_agreement.json"), "utf8"));
  const vr = JSON.parse(fs.readFileSync(path.join(out, "06_verification.json"), "utf8"));
  const ledger = new adp.AdpLedger();
  const input = () => ({ spec, vr, mandateBoundAcceptanceSpecHash: adp.acceptanceSpecHash(spec), deliveryIsReferenceable: true,
    issuerKeyResolver: new adp.StaticKeyResolver({ [keys.requester.kid]: keys.requester.publicKey }), ledger, requireProviderAck: keys.provider.publicKey });
  ledger.checkAndRecordNonce(vr.dealId, vr.verifierId, vr.nonce);
  assert.equal(adp.evaluateSettlement(input()).decision, "ALLOWED");
  assert.throws(() => ledger.checkAndRecordNonce(vr.dealId, vr.verifierId, vr.nonce), /nonce/);                 // same result again
  ledger.checkAndRecordNonce(vr.dealId, vr.verifierId, "fresh-nonce");
  assert.throws(() => adp.evaluateSettlement(input()), (e) => e.code === "ALREADY_SETTLED");                   // deal already released once
});
