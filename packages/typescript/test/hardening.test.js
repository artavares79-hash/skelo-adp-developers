"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
const node_test_1 = require("node:test");
const strict_1 = __importDefault(require("node:assert/strict"));
const index_1 = require("agent-deal-protocol");
// Hardening F1-F4 (audit 2026-12-23): secure defaults, mirrors tests/test_hardening_core.py of the Python reference.
const PRIV = "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f";
const PUB = "A6EHv_POEL4dcN0Y50vAmWfk1jCbpQ1fHdyGZBJVMbg";
const resolver = new index_1.StaticKeyResolver({ "did:key:buyer-a-1": PUB, "did:key:buyer-verifier-1": PUB });
const IN = new Date("2026-09-22T10:05:00Z");
const LATE = new Date("2026-09-22T10:30:00Z");
function make(opts = {}) {
    const deliveryHash = (0, index_1.deliveryHashOf)({ totals: { A: 1 } });
    const su = {
        specVersion: "adp-acceptance/0.1", dealId: "deal-h-1", subjectHash: "98".repeat(32),
        verificationMethod: { type: "hash-equals", algorithm: "sha-256", canonicalization: "JCS-RFC8785" },
        acceptanceCondition: { expectedHash: deliveryHash },
        verifierAuthorization: { mode: "designated-key", verifierKeyId: "did:key:buyer-verifier-1", verifierPubKey: PUB },
        validity: { notBefore: opts.notBefore ?? "2026-09-22T10:00:00Z", notAfter: opts.notAfter ?? "2026-09-22T10:10:00Z" },
        evidenceRequirements: ["delivery-hash"], issuer: "agent:buyer-a.example",
    };
    const spec = { ...su, signature: (0, index_1.signObject)(su, "did:key:buyer-a-1", PRIV, PUB) };
    const specHash = (0, index_1.acceptanceSpecHash)(spec);
    const vu = {
        resultVersion: "adp-verification/0.1", dealId: spec.dealId, acceptanceSpecHash: specHash, deliveryHash,
        verifierId: "did:key:buyer-verifier-1", result: opts.result ?? "PASS", evidenceRefs: [{ type: "delivery-hash", hash: deliveryHash }],
        timestamp: opts.ts ?? "2026-09-22T10:04:12Z", nonce: opts.nonce ?? "n-1",
    };
    const vr = { ...vu, signature: (0, index_1.signObject)(vu, "did:key:buyer-verifier-1", PRIV, PUB) };
    return { spec, vr, specHash };
}
const run = (m, ledger, extra = {}) => (0, index_1.evaluateSettlement)({ spec: m.spec, vr: m.vr, mandateBoundAcceptanceSpecHash: m.specHash, deliveryIsReferenceable: true, issuerKeyResolver: resolver, ledger, ...extra });
const code = (f) => { try {
    f();
}
catch (e) {
    return e instanceof index_1.AdpError ? e.code : "OTHER:" + String(e);
} return "NO_ERROR"; };
(0, node_test_1.test)("F1 expired deal is refused under the default policy; inside the window and at notAfter it is allowed", () => {
    const m = make();
    strict_1.default.equal(code(() => run(m, new index_1.AdpLedger(), { now: LATE })), "VERIFICATION_EXPIRED");
    strict_1.default.equal(code(() => run(m, new index_1.AdpLedger())), "VERIFICATION_EXPIRED"); // real clock: the 2026-09 window is over
    strict_1.default.equal(run(m, new index_1.AdpLedger(), { now: IN }).decision, "ALLOWED");
    strict_1.default.equal(run(m, new index_1.AdpLedger(), { now: new Date("2026-09-22T10:10:00Z") }).decision, "ALLOWED");
    strict_1.default.equal(code(() => run(m, new index_1.AdpLedger(), { now: new Date("2026-09-22T10:10:01Z") })), "VERIFICATION_EXPIRED");
});
(0, node_test_1.test)("F1 a refused attempt does not consume the release", () => {
    const m = make();
    const ledger = new index_1.AdpLedger();
    strict_1.default.equal(code(() => run(m, ledger, { now: LATE })), "VERIFICATION_EXPIRED");
    strict_1.default.equal(ledger.isSettled(m.vr.dealId, m.specHash), false);
    strict_1.default.equal(run(m, ledger, { now: IN }).decision, "ALLOWED");
});
(0, node_test_1.test)("F1 a result stamped in the future and a legacy policy by name", () => {
    const m = make();
    strict_1.default.equal(code(() => run(m, new index_1.AdpLedger(), { now: new Date("2026-09-22T09:58:00Z") })), "VERIFICATION_EXPIRED");
    strict_1.default.equal(run(m, new index_1.AdpLedger(), { expiryPolicy: "result-timestamp-only" }).decision, "ALLOWED");
    strict_1.default.throws(() => run(m, new index_1.AdpLedger(), { expiryPolicy: "whenever" }));
});
(0, node_test_1.test)("F2 timestamps without timezone, garbage and non-strings fail closed with VERIFICATION_EXPIRED", () => {
    for (const bad of ["2026-09-22T10:04:12", "2026-09-22 10:04:12Z", "yesterday", "", "2026-13-45T10:04:12Z"]) {
        strict_1.default.equal(code(() => (0, index_1.parseRfc3339)(bad)), "VERIFICATION_EXPIRED", bad);
    }
    strict_1.default.equal(code(() => (0, index_1.parseRfc3339)(12345)), "VERIFICATION_EXPIRED");
    strict_1.default.equal(code(() => run(make({ ts: "2026-09-22T10:04:12" }), new index_1.AdpLedger(), { now: IN })), "VERIFICATION_EXPIRED");
    strict_1.default.equal(code(() => run(make({ notAfter: "2026-09-22T10:10:00" }), new index_1.AdpLedger(), { now: IN })), "VERIFICATION_EXPIRED");
    strict_1.default.equal((0, index_1.parseRfc3339)("2026-09-22T12:04:12+02:00"), Date.parse("2026-09-22T10:04:12Z"));
});
(0, node_test_1.test)("F4 SETTLED is only reachable with the ALLOWED decision of THIS deal whose release is consumed", () => {
    const m = make();
    const ledger = new index_1.AdpLedger();
    const sm = (id) => { const x = new index_1.DealStateMachine(id); x.transitionTo("ACCEPTANCE_LOCKED"); x.transitionTo("DELIVERED"); x.transitionTo("VERIFIED_PASS"); return x; };
    strict_1.default.throws(() => sm("deal-h-1").transitionTo("SETTLED"));
    strict_1.default.throws(() => sm("deal-h-1").transitionTo("SETTLED", { decision: "ALLOWED" })); // forged look-alike
    const decision = run(m, ledger, { now: IN });
    strict_1.default.throws(() => sm("other-deal").transitionTo("SETTLED", decision)); // another deal
    strict_1.default.throws(() => sm("deal-h-1").transitionTo("SETTLED", structuredClone(decision))); // a copy is not the issued object
    const ok = sm("deal-h-1");
    ok.transitionTo("SETTLED", decision);
    strict_1.default.equal(ok.current, "SETTLED");
});
(0, node_test_1.test)("F4 FAIL never produces a decision that can settle; double settlement is refused", () => {
    const f = make({ result: "FAIL", nonce: "n-f" });
    const d = run(f, new index_1.AdpLedger(), { now: IN });
    strict_1.default.equal(d.decision, "DENIED");
    const sm = new index_1.DealStateMachine("deal-h-1");
    ["ACCEPTANCE_LOCKED", "DELIVERED", "VERIFIED_PASS"].forEach((s) => sm.transitionTo(s));
    strict_1.default.throws(() => sm.transitionTo("SETTLED", d));
    const m = make();
    const ledger = new index_1.AdpLedger();
    run(m, ledger, { now: IN });
    strict_1.default.equal(code(() => run(m, ledger, { now: IN })), "ALREADY_SETTLED");
});
(0, node_test_1.test)("F4 a SETTLED DealRecord needs the signed PASS VerificationResult as proof", () => {
    const m = make();
    const entries = [
        { type: "adp.acceptance_spec", hash: m.specHash }, { type: "adp.verification_result", hash: (0, index_1.verificationResultHash)(m.vr) },
        { type: "a2a.artifact", hash: m.vr.deliveryHash }, { type: "adp.owner_authorization", hash: "22".repeat(32) },
    ];
    const proof = { verificationResult: m.vr, verifierPubKey: PUB };
    strict_1.default.equal((0, index_1.buildDealRecord)("deal-h-1", entries, "SETTLED", proof).outcome, "SETTLED");
    strict_1.default.throws(() => (0, index_1.buildDealRecord)("deal-h-1", entries, "SETTLED")); // no proof
    strict_1.default.throws(() => (0, index_1.buildDealRecord)("deal-h-1", entries, "SETTLED", { ...proof, verifierPubKey: "AAAA" })); // wrong key
    strict_1.default.throws(() => (0, index_1.buildDealRecord)("other", entries, "SETTLED", proof)); // other deal
    strict_1.default.throws(() => (0, index_1.buildDealRecord)("deal-h-1", entries.map((e) => (e.type === "adp.verification_result" ? { ...e, hash: "33".repeat(32) } : e)), "SETTLED", proof));
    const failed = make({ result: "FAIL", nonce: "n-f" });
    strict_1.default.throws(() => (0, index_1.buildDealRecord)("deal-h-1", entries, "SETTLED", { verificationResult: failed.vr, verifierPubKey: PUB }));
    strict_1.default.throws(() => (0, index_1.buildDealRecord)("deal-h-1", entries, "SETTLED", { verificationResult: { ...m.vr, nonce: "tampered" }, verifierPubKey: PUB }));
    const rejected = (0, index_1.buildDealRecord)("deal-h-1", entries, "REJECTED"); // REJECTED needs no proof
    strict_1.default.equal(rejected.outcome, "REJECTED");
});
(0, node_test_1.test)("payment-free profile requires the provider key", () => {
    strict_1.default.equal(code(() => run(make(), new index_1.AdpLedger(), { now: IN, profile: "payment-free" })), "INVALID_SIGNATURE");
});
