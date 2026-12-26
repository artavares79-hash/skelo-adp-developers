"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
const node_test_1 = require("node:test");
const strict_1 = __importDefault(require("node:assert/strict"));
const index_1 = require("agent-deal-protocol");
// §0 of the test vectors file — the only key material used across all vectors.
const VERIFIER_PUB = "A6EHv_POEL4dcN0Y50vAmWfk1jCbpQ1fHdyGZBJVMbg";
const VERIFIER_PRIV_HEX = "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f";
function resignVerificationResult(vr) {
    const { signature, ...rest } = vr;
    const sig = (0, index_1.signObject)(rest, vr.verifierId, VERIFIER_PRIV_HEX, VERIFIER_PUB);
    return { ...rest, signature: sig };
}
const resolver = new index_1.StaticKeyResolver({
    "did:key:buyer-a-1": VERIFIER_PUB,
    "did:key:buyer-verifier-1": VERIFIER_PUB,
});
const specP2 = {
    specVersion: "adp-acceptance/0.1",
    dealId: "8f14e45f-ceea-467e-9c99-2c8e3b6a1c1f",
    subjectHash: "9837630e92998ac2ead4300b63ecd9569db49b7ffb15e3a50d8f298f0ebc70cd",
    verificationMethod: { type: "hash-equals", algorithm: "sha-256", canonicalization: "JCS-RFC8785" },
    acceptanceCondition: { expectedHash: "5770e1a47a18adf70baf4b335998bfc10d4df98927e6878a556ef26825f83d10" },
    verifierAuthorization: {
        mode: "designated-key",
        verifierKeyId: "did:key:buyer-verifier-1",
        verifierPubKey: VERIFIER_PUB,
    },
    validity: { notBefore: "2026-09-22T10:00:00Z", notAfter: "2026-09-22T10:10:00Z" },
    evidenceRequirements: ["delivery-hash"],
    issuer: "agent:buyer-a.example",
    signature: {
        alg: "EdDSA",
        kid: "did:key:buyer-a-1",
        sig: "c6TdGJyg9rZnfV8_etSlodXCZSZr7EUMcyB-Ct2_QcOwabOW9EXnRPZisLKmQE-BI8gmjMbZr2vHUC-bEshLBQ",
    },
};
const vrP3 = {
    resultVersion: "adp-verification/0.1",
    dealId: "8f14e45f-ceea-467e-9c99-2c8e3b6a1c1f",
    acceptanceSpecHash: "a371ac92c8fae7e017d259ebeac4910b917a46ad029e35d16b4a4de12418633d",
    deliveryHash: "5770e1a47a18adf70baf4b335998bfc10d4df98927e6878a556ef26825f83d10",
    verifierId: "did:key:buyer-verifier-1",
    result: "PASS",
    evidenceRefs: [{ type: "delivery-hash", hash: "5770e1a47a18adf70baf4b335998bfc10d4df98927e6878a556ef26825f83d10" }],
    timestamp: "2026-09-22T10:04:12Z",
    nonce: "a1e3f9c2-4b7d-4e21-9a10-000000000001",
    signature: {
        alg: "EdDSA",
        kid: "did:key:buyer-verifier-1",
        sig: "8ZqhcPOb4_tMGG84ovW4dcoisiLheH43LpN1X5Hc_HzR-SbHLI5Iam_9yihglyoYtxUvGX1ltCvrNhfzVd4ABQ",
    },
};
const P4_ENTRIES = [
    { type: "x402.settlement", hash: "bcd7b2ff52e703ec73de8603f71a0ccff8b5e41922107b7b35d966c561d22d5c" },
    { type: "a2a.task", hash: "9749c77a6ce453ed84e4c632473c1f2f2c8c508b40dd29554d4f0f758dbe705f" },
    { type: "ap2.open_mandate", hash: "a9471792f92278a53800b2858ab8f0f205dc9947fdb56d894d23dfed360616bf" },
    { type: "adp.verification_result", hash: "f04cddf009898aa361d6c033925ecfc06a0f7bb7382d5720afb5bb0e610911af" },
    { type: "a2a.artifact", hash: "5770e1a47a18adf70baf4b335998bfc10d4df98927e6878a556ef26825f83d10" },
    { type: "adp.acceptance_spec", hash: "a371ac92c8fae7e017d259ebeac4910b917a46ad029e35d16b4a4de12418633d" },
];
(0, node_test_1.test)("P1 — canonicalization/hash determinism, integral-float rendering (44.0 -> 44)", () => {
    const a = { totals: { A: 120.5, B: 44.0 } };
    const b = { totals: { B: 44.0, A: 120.5 } };
    const bytesA = (0, index_1.canonicalBytes)(a);
    const bytesB = (0, index_1.canonicalBytes)(b);
    strict_1.default.equal(bytesA.toString("utf8"), '{"totals":{"A":120.5,"B":44}}');
    strict_1.default.equal(bytesA.toString("utf8"), bytesB.toString("utf8"));
    const hash = (0, index_1.sha256Hex)(bytesA);
    strict_1.default.equal(hash, "5770e1a47a18adf70baf4b335998bfc10d4df98927e6878a556ef26825f83d10");
});
(0, node_test_1.test)("P2 — AcceptanceSpec hash + signature", () => {
    const hash = (0, index_1.acceptanceSpecHash)(specP2);
    strict_1.default.equal(hash, "a371ac92c8fae7e017d259ebeac4910b917a46ad029e35d16b4a4de12418633d");
    const signingInput = (0, index_1.canonicalizeValue)(Object.fromEntries(Object.entries(specP2).filter(([k]) => k !== "signature")));
    strict_1.default.equal(signingInput, '{"acceptanceCondition":{"expectedHash":"5770e1a47a18adf70baf4b335998bfc10d4df98927e6878a556ef26825f83d10"},"dealId":"8f14e45f-ceea-467e-9c99-2c8e3b6a1c1f","evidenceRequirements":["delivery-hash"],"issuer":"agent:buyer-a.example","specVersion":"adp-acceptance/0.1","subjectHash":"9837630e92998ac2ead4300b63ecd9569db49b7ffb15e3a50d8f298f0ebc70cd","validity":{"notAfter":"2026-09-22T10:10:00Z","notBefore":"2026-09-22T10:00:00Z"},"verificationMethod":{"algorithm":"sha-256","canonicalization":"JCS-RFC8785","type":"hash-equals"},"verifierAuthorization":{"mode":"designated-key","verifierKeyId":"did:key:buyer-verifier-1","verifierPubKey":"A6EHv_POEL4dcN0Y50vAmWfk1jCbpQ1fHdyGZBJVMbg"}}');
    strict_1.default.doesNotThrow(() => (0, index_1.verifyObjectSignature)(specP2, resolver));
});
(0, node_test_1.test)("P3 — VerificationResult PASS: hash, signature, settlement ALLOWED", () => {
    const hash = (0, index_1.verificationResultHash)(vrP3);
    strict_1.default.equal(hash, "f04cddf009898aa361d6c033925ecfc06a0f7bb7382d5720afb5bb0e610911af");
    strict_1.default.doesNotThrow(() => (0, index_1.verifyAgainstEmbeddedKey)(vrP3, specP2.verifierAuthorization.verifierPubKey));
    const ledger = new index_1.AdpLedger();
    ledger.checkAndRecordNonce(vrP3.dealId, vrP3.verifierId, vrP3.nonce);
    const decision = (0, index_1.evaluateSettlement)({ expiryPolicy: "result-timestamp-only", /* fixed historical fixture dates */
        spec: specP2,
        vr: vrP3,
        mandateBoundAcceptanceSpecHash: (0, index_1.acceptanceSpecHash)(specP2),
        deliveryIsReferenceable: true,
        issuerKeyResolver: resolver,
        ledger,
    });
    strict_1.default.deepEqual(decision, { decision: "ALLOWED" });
});
(0, node_test_1.test)("P4 — DealRecord chainHash reproducible regardless of collection order", () => {
    const chain = (0, index_1.computeChainHash)(P4_ENTRIES);
    strict_1.default.equal(chain, "8690a4fa86ed8331bd54622a39212c6e46d2c7f1b5257a044ddeb516e9b9f7e2");
    strict_1.default.deepEqual((0, index_1.sortedEntryTypes)(P4_ENTRIES), [
        "a2a.artifact",
        "a2a.task",
        "adp.acceptance_spec",
        "adp.verification_result",
        "ap2.open_mandate",
        "x402.settlement",
    ]);
    const shuffled = [...P4_ENTRIES].reverse();
    strict_1.default.equal((0, index_1.computeChainHash)(shuffled), chain);
});
(0, node_test_1.test)("N1 — tampered delivery hash yields FAIL, settlement DENIED", () => {
    const tamperedDeliveryHash = (0, index_1.deliveryHashOf)({ totals: { A: 120.5, B: 44.1 } });
    strict_1.default.equal(tamperedDeliveryHash, "5a8e3fc811819c2c0a14cfac0fd583f57c8fc2fd7ff62c925a6dadfc701444d6");
    strict_1.default.notEqual(tamperedDeliveryHash, specP2.acceptanceCondition.expectedHash);
    const failVr = {
        ...vrP3,
        deliveryHash: tamperedDeliveryHash,
        result: "FAIL",
        evidenceRefs: [{ type: "delivery-hash", hash: tamperedDeliveryHash }],
        nonce: "a1e3f9c2-4b7d-4e21-9a10-000000000002",
        signature: {
            alg: "EdDSA",
            kid: "did:key:buyer-verifier-1",
            sig: "4pSx1t0FNjzKNHCxCPN2vq6I5-Dr7n4AeBufZgJWZPHdhxcCKUZuOyhDQtAq5ZHLexz4e1Z0Up3AgoL-VQCmDQ",
        },
    };
    strict_1.default.equal((0, index_1.verificationResultHash)(failVr), "c530273dc816fa4ac9ba7fae1016f272b41a3c4b1d8a542e72a62f7237dbdc94");
    strict_1.default.doesNotThrow(() => (0, index_1.verifyAgainstEmbeddedKey)(failVr, specP2.verifierAuthorization.verifierPubKey));
    const ledger = new index_1.AdpLedger();
    ledger.checkAndRecordNonce(failVr.dealId, failVr.verifierId, failVr.nonce);
    const decision = (0, index_1.evaluateSettlement)({ expiryPolicy: "result-timestamp-only", /* fixed historical fixture dates */
        spec: specP2,
        vr: failVr,
        mandateBoundAcceptanceSpecHash: (0, index_1.acceptanceSpecHash)(specP2),
        deliveryIsReferenceable: true,
        issuerKeyResolver: resolver,
        ledger,
    });
    strict_1.default.deepEqual(decision, { decision: "DENIED", reason: "VerificationResult.result is FAIL" });
});
(0, node_test_1.test)("N2 — ACCEPTANCE_SPEC_MISMATCH", () => {
    const ledger = new index_1.AdpLedger();
    const badVr = { ...vrP3, acceptanceSpecHash: "0".repeat(65) };
    strict_1.default.throws(() => (0, index_1.evaluateSettlement)({ expiryPolicy: "result-timestamp-only", /* fixed historical fixture dates */
        spec: specP2,
        vr: badVr,
        mandateBoundAcceptanceSpecHash: (0, index_1.acceptanceSpecHash)(specP2),
        deliveryIsReferenceable: true,
        issuerKeyResolver: resolver,
        ledger,
    }), (err) => err instanceof index_1.AdpError && err.code === "ACCEPTANCE_SPEC_MISMATCH");
});
(0, node_test_1.test)("N3 — UNAUTHORIZED_VERIFIER is reported before signature validity", () => {
    const ledger = new index_1.AdpLedger();
    const badVr = { ...vrP3, verifierId: "did:key:someone-else" };
    strict_1.default.throws(() => (0, index_1.evaluateSettlement)({ expiryPolicy: "result-timestamp-only", /* fixed historical fixture dates */
        spec: specP2,
        vr: badVr,
        mandateBoundAcceptanceSpecHash: (0, index_1.acceptanceSpecHash)(specP2),
        deliveryIsReferenceable: true,
        issuerKeyResolver: resolver,
        ledger,
    }), (err) => err instanceof index_1.AdpError && err.code === "UNAUTHORIZED_VERIFIER");
});
(0, node_test_1.test)("N4 — signature tampering after signing invalidates the signature", () => {
    const tampered = { ...vrP3, result: "FAIL" };
    const newHash = (0, index_1.verificationResultHash)(tampered);
    strict_1.default.equal(newHash, "b8c1a237b4bf356e415f7280b9a0e02daf66798c099b712e8df7891193044b94");
    strict_1.default.notEqual(newHash, (0, index_1.verificationResultHash)(vrP3));
    strict_1.default.throws(() => (0, index_1.verifyAgainstEmbeddedKey)(tampered, specP2.verifierAuthorization.verifierPubKey), (err) => err instanceof index_1.AdpError && err.code === "INVALID_SIGNATURE");
});
(0, node_test_1.test)("N5 — replayed nonce for the same (dealId, verifierId) is discarded", () => {
    const ledger = new index_1.AdpLedger();
    ledger.checkAndRecordNonce(vrP3.dealId, vrP3.verifierId, vrP3.nonce);
    strict_1.default.throws(() => ledger.checkAndRecordNonce(vrP3.dealId, vrP3.verifierId, vrP3.nonce), (err) => err instanceof index_1.NonceReplayError);
});
(0, node_test_1.test)("N6 — ALREADY_SETTLED on double-settlement attempt with new nonce", () => {
    const ledger = new index_1.AdpLedger();
    ledger.checkAndRecordNonce(vrP3.dealId, vrP3.verifierId, vrP3.nonce);
    const first = (0, index_1.evaluateSettlement)({ expiryPolicy: "result-timestamp-only", /* fixed historical fixture dates */
        spec: specP2,
        vr: vrP3,
        mandateBoundAcceptanceSpecHash: (0, index_1.acceptanceSpecHash)(specP2),
        deliveryIsReferenceable: true,
        issuerKeyResolver: resolver,
        ledger,
    });
    strict_1.default.deepEqual(first, { decision: "ALLOWED" });
    const secondVr = resignVerificationResult({
        ...vrP3,
        nonce: "a1e3f9c2-4b7d-4e21-9a10-000000000099",
    });
    ledger.checkAndRecordNonce(secondVr.dealId, secondVr.verifierId, secondVr.nonce);
    strict_1.default.throws(() => (0, index_1.evaluateSettlement)({ expiryPolicy: "result-timestamp-only", /* fixed historical fixture dates */
        spec: specP2,
        vr: secondVr,
        mandateBoundAcceptanceSpecHash: (0, index_1.acceptanceSpecHash)(specP2),
        deliveryIsReferenceable: true,
        issuerKeyResolver: resolver,
        ledger,
    }), (err) => err instanceof index_1.AdpError && err.code === "ALREADY_SETTLED");
});
(0, node_test_1.test)("N7 — VERIFICATION_EXPIRED when timestamp is after validity.notAfter", () => {
    const ledger = new index_1.AdpLedger();
    const lateVr = resignVerificationResult({ ...vrP3, timestamp: "2026-09-22T10:15:00Z" });
    ledger.checkAndRecordNonce(lateVr.dealId, lateVr.verifierId, lateVr.nonce);
    strict_1.default.throws(() => (0, index_1.evaluateSettlement)({ expiryPolicy: "result-timestamp-only", /* fixed historical fixture dates */
        spec: specP2,
        vr: lateVr,
        mandateBoundAcceptanceSpecHash: (0, index_1.acceptanceSpecHash)(specP2),
        deliveryIsReferenceable: true,
        issuerKeyResolver: resolver,
        ledger,
    }), (err) => err instanceof index_1.AdpError && err.code === "VERIFICATION_EXPIRED");
});
(0, node_test_1.test)("N8 — DEAL_ID_COLLISION on same dealId with a different tuple", () => {
    const ledger = new index_1.AdpLedger();
    const specHash = (0, index_1.acceptanceSpecHash)(specP2);
    ledger.bindDealId(specP2.dealId, specP2.issuer, "agent:provider-b.example", specHash);
    strict_1.default.throws(() => ledger.bindDealId(specP2.dealId, "agent:someone-else.example", "agent:provider-b.example", "deadbeef".repeat(8)), (err) => err instanceof index_1.AdpError && err.code === "DEAL_ID_COLLISION");
});
(0, node_test_1.test)("N9 — chainHash tampering detection", () => {
    const tamperedEntries = P4_ENTRIES.map((e) => e.type === "a2a.artifact"
        ? { type: "a2a.artifact", hash: "5a8e3fc811819c2c0a14cfac0fd583f57c8fc2fd7ff62c925a6dadfc701444d6" }
        : e);
    const chain = (0, index_1.computeChainHash)(tamperedEntries);
    strict_1.default.equal(chain, "40be016aed3772df4a55fd8ce9982728a43947bca62d46ee0037b349547e6397");
    strict_1.default.notEqual(chain, (0, index_1.computeChainHash)(P4_ENTRIES));
});
(0, node_test_1.test)("N10 — duplicate entries[].type rejects chainHash computation", () => {
    const withDuplicate = [
        ...P4_ENTRIES,
        { type: "a2a.artifact", hash: "01".repeat(33) },
    ];
    strict_1.default.throws(() => (0, index_1.computeChainHash)(withDuplicate), index_1.InvalidDealRecordError);
});
