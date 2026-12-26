"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
const node_test_1 = require("node:test");
const strict_1 = __importDefault(require("node:assert/strict"));
const index_1 = require("agent-deal-protocol");
const BUYER_PRIV_HEX = "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f";
const BUYER_PUB = "A6EHv_POEL4dcN0Y50vAmWfk1jCbpQ1fHdyGZBJVMbg";
const resolver = new index_1.StaticKeyResolver({
    "did:key:buyer-a-1": BUYER_PUB,
    "did:key:buyer-verifier-1": BUYER_PUB,
});
/** T1 §13 — end-to-end: AcceptanceSpec -> Delivery -> VerificationResult PASS -> Settlement ALLOWED -> DealRecord. */
(0, node_test_1.test)("T1 positive path: AcceptanceSpec -> Delivery -> PASS -> ALLOWED -> DealRecord", () => {
    const deliveryContent = { totals: { A: 120.5, B: 44.0 } };
    const deliveryHash = (0, index_1.deliveryHashOf)(deliveryContent);
    const specUnsigned = {
        specVersion: "adp-acceptance/0.1",
        dealId: "8f14e45f-ceea-467e-9c99-2c8e3b6a1c1f",
        subjectHash: "9837630e92998ac2ead4300b63ecd9569db49b7ffb15e3a50d8f298f0ebc70cd",
        verificationMethod: { type: "hash-equals", algorithm: "sha-256", canonicalization: "JCS-RFC8785" },
        acceptanceCondition: { expectedHash: deliveryHash },
        verifierAuthorization: {
            mode: "designated-key",
            verifierKeyId: "did:key:buyer-verifier-1",
            verifierPubKey: BUYER_PUB,
        },
        validity: { notBefore: "2026-09-22T10:00:00Z", notAfter: "2026-09-22T10:10:00Z" },
        evidenceRequirements: ["delivery-hash"],
        issuer: "agent:buyer-a.example",
    };
    const specSig = (0, index_1.signObject)(specUnsigned, "did:key:buyer-a-1", BUYER_PRIV_HEX, BUYER_PUB);
    const spec = { ...specUnsigned, signature: specSig };
    const sm = new index_1.DealStateMachine();
    sm.transitionTo("ACCEPTANCE_LOCKED");
    strict_1.default.doesNotThrow(() => (0, index_1.verifyObjectSignature)(spec, resolver));
    const specHash = (0, index_1.acceptanceSpecHash)(spec);
    strict_1.default.equal(specHash, "a371ac92c8fae7e017d259ebeac4910b917a46ad029e35d16b4a4de12418633d");
    sm.transitionTo("DELIVERED");
    const vrUnsigned = {
        resultVersion: "adp-verification/0.1",
        dealId: spec.dealId,
        acceptanceSpecHash: specHash,
        deliveryHash,
        verifierId: spec.verifierAuthorization.verifierKeyId,
        result: "PASS",
        evidenceRefs: [{ type: "delivery-hash", hash: deliveryHash }],
        timestamp: "2026-09-22T10:04:12Z",
        nonce: "a1e3f9c2-4b7d-4e21-9a10-000000000001",
    };
    const vrSig = (0, index_1.signObject)(vrUnsigned, spec.verifierAuthorization.verifierKeyId, BUYER_PRIV_HEX, BUYER_PUB);
    const vr = { ...vrUnsigned, signature: vrSig };
    const vrHash = (0, index_1.verificationResultHash)(vr);
    strict_1.default.equal(vrHash, "f04cddf009898aa361d6c033925ecfc06a0f7bb7382d5720afb5bb0e610911af");
    sm.transitionTo("VERIFIED_PASS");
    const ledger = new index_1.AdpLedger();
    ledger.bindDealId(spec.dealId, spec.issuer, "agent:provider-b.example", specHash);
    ledger.checkAndRecordNonce(vr.dealId, vr.verifierId, vr.nonce);
    const decision = (0, index_1.evaluateSettlement)({ expiryPolicy: "result-timestamp-only", /* fixed historical fixture dates */
        spec,
        vr,
        mandateBoundAcceptanceSpecHash: specHash,
        deliveryIsReferenceable: true,
        issuerKeyResolver: resolver,
        ledger,
    });
    strict_1.default.deepEqual(decision, { decision: "ALLOWED" });
    sm.transitionTo("SETTLED", decision);
    strict_1.default.equal(sm.current, "SETTLED");
    const entries = [
        { type: "a2a.artifact", hash: deliveryHash },
        { type: "adp.acceptance_spec", hash: specHash },
        { type: "adp.verification_result", hash: vrHash },
        { type: "ap2.open_mandate", hash: "a9471792f92278a53800b2858ab8f0f205dc9947fdb56d894d23dfed360616bf" },
    ];
    const chainHash = (0, index_1.computeChainHash)(entries);
    const dealRecord = {
        recordVersion: "adp-record/0.1",
        dealId: spec.dealId,
        entries,
        chainHash,
        outcome: "SETTLED",
    };
    strict_1.default.equal(dealRecord.outcome, "SETTLED");
});
/** T1 manipulation case: tampered delivery -> FAIL -> Settlement DENIED. */
(0, node_test_1.test)("T1 manipulation path: tampered delivery -> FAIL -> DENIED", () => {
    const deliveryContent = { totals: { A: 120.5, B: 44.0 } };
    const deliveryHash = (0, index_1.deliveryHashOf)(deliveryContent);
    const specUnsigned = {
        specVersion: "adp-acceptance/0.1",
        dealId: "8f14e45f-ceea-467e-9c99-2c8e3b6a1c1f",
        subjectHash: "9837630e92998ac2ead4300b63ecd9569db49b7ffb15e3a50d8f298f0ebc70cd",
        verificationMethod: { type: "hash-equals", algorithm: "sha-256", canonicalization: "JCS-RFC8785" },
        acceptanceCondition: { expectedHash: deliveryHash },
        verifierAuthorization: {
            mode: "designated-key",
            verifierKeyId: "did:key:buyer-verifier-1",
            verifierPubKey: BUYER_PUB,
        },
        validity: { notBefore: "2026-09-22T10:00:00Z", notAfter: "2026-09-22T10:10:00Z" },
        evidenceRequirements: ["delivery-hash"],
        issuer: "agent:buyer-a.example",
    };
    const specSig = (0, index_1.signObject)(specUnsigned, "did:key:buyer-a-1", BUYER_PRIV_HEX, BUYER_PUB);
    const spec = { ...specUnsigned, signature: specSig };
    const specHash = (0, index_1.acceptanceSpecHash)(spec);
    const tamperedDelivery = { totals: { A: 120.5, B: 44.1 } };
    const tamperedHash = (0, index_1.deliveryHashOf)(tamperedDelivery);
    strict_1.default.notEqual(tamperedHash, deliveryHash);
    const vrUnsigned = {
        resultVersion: "adp-verification/0.1",
        dealId: spec.dealId,
        acceptanceSpecHash: specHash,
        deliveryHash: tamperedHash,
        verifierId: spec.verifierAuthorization.verifierKeyId,
        result: "FAIL",
        evidenceRefs: [{ type: "delivery-hash", hash: tamperedHash }],
        timestamp: "2026-09-22T10:04:12Z",
        nonce: "a1e3f9c2-4b7d-4e21-9a10-000000000002",
    };
    const vrSig = (0, index_1.signObject)(vrUnsigned, spec.verifierAuthorization.verifierKeyId, BUYER_PRIV_HEX, BUYER_PUB);
    const vr = { ...vrUnsigned, signature: vrSig };
    const ledger = new index_1.AdpLedger();
    ledger.checkAndRecordNonce(vr.dealId, vr.verifierId, vr.nonce);
    const decision = (0, index_1.evaluateSettlement)({ expiryPolicy: "result-timestamp-only", /* fixed historical fixture dates */
        spec,
        vr,
        mandateBoundAcceptanceSpecHash: specHash,
        deliveryIsReferenceable: true,
        issuerKeyResolver: resolver,
        ledger,
    });
    strict_1.default.deepEqual(decision, { decision: "DENIED", reason: "VerificationResult.result is FAIL" });
});
