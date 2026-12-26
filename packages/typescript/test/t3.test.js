"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
const node_test_1 = require("node:test");
const strict_1 = __importDefault(require("node:assert/strict"));
const node_fs_1 = require("node:fs");
const node_path_1 = require("node:path");
const index_1 = require("agent-deal-protocol");
/** T3 (payment-free profile, ADP v0.1.2): the SAME language-neutral vectors the Python reference runs (conformance-v012/t3-payment-free-vectors.json). */
const VECTORS = JSON.parse((0, node_fs_1.readFileSync)((0, node_path_1.resolve)(__dirname, "../vectors/t3-payment-free-vectors.json"), "utf8"));
const DEAL_ID = "3c1f6a52-7d0e-4b8a-9a52-6f2f0b1d7e33";
for (const c of VECTORS.settlementCases) {
    (0, node_test_1.test)(`T3 vector ${c.id}: ${c.description}`, () => {
        const ledger = new index_1.AdpLedger();
        for (const st of c.steps) {
            let observed;
            try {
                ledger.checkAndRecordNonce(st.vr.dealId, st.vr.verifierId, st.vr.nonce);
                const out = (0, index_1.evaluateSettlement)({ expiryPolicy: "result-timestamp-only", /* fixed historical fixture dates */
                    spec: st.spec,
                    vr: st.vr,
                    mandateBoundAcceptanceSpecHash: st.boundSpecHash,
                    deliveryIsReferenceable: st.actualDeliveryHash === st.vr.deliveryHash,
                    issuerKeyResolver: new index_1.StaticKeyResolver({ [st.spec.signature.kid]: st.issuerPubKey }),
                    ledger,
                    requireProviderAck: st.requireProviderAck ?? undefined,
                    evidencePolicy: st.evidencePolicy,
                });
                observed = { decision: out.decision, reason: out.decision === "DENIED" ? out.reason : "" };
            }
            catch (e) {
                if (e instanceof index_1.NonceReplayError)
                    observed = { error: "NONCE_REPLAY" };
                else if (e instanceof index_1.AdpError)
                    observed = { error: e.code };
                else
                    throw e;
            }
            if (st.expect.error !== undefined) {
                strict_1.default.equal(observed.error, st.expect.error, `${c.id}: ${JSON.stringify(observed)}`);
            }
            else {
                strict_1.default.equal(observed.decision, st.expect.decision, `${c.id}: ${JSON.stringify(observed)}`);
                if (st.expect.reasonPrefix)
                    strict_1.default.ok(observed.reason.startsWith(st.expect.reasonPrefix), `${c.id}: ${observed.reason}`);
            }
        }
    });
}
for (const c of VECTORS.dealRecordCases) {
    (0, node_test_1.test)(`T3 record ${c.id}: ${c.description}`, () => {
        let observed;
        try {
            observed = { ok: true, chainHash: (0, index_1.buildDealRecord)(DEAL_ID, c.entries, c.outcome, undefined, "legacy-unchecked").chainHash };
        }
        catch (e) {
            if (!(e instanceof index_1.InvalidDealRecordError))
                throw e;
            observed = { error: e.message.split(":")[0] };
        }
        strict_1.default.deepEqual(observed, c.expect);
    });
}
(0, node_test_1.test)("T3 interop: TS-signed providerAck is byte-identical to the Python-signed one (Ed25519 is deterministic)", () => {
    const provider = VECTORS.keys.provider;
    const s02 = VECTORS.settlementCases.find((c) => c.id === "S02").steps[0];
    const { providerAck, ...bare } = s02.spec;
    const seedHex = "03".repeat(32);
    const acked = (0, index_1.signProviderAck)(bare, provider.kid, seedHex, provider.pub);
    strict_1.default.deepEqual(acked.providerAck, providerAck);
    strict_1.default.equal((0, index_1.acceptanceSpecHash)(acked), (0, index_1.acceptanceSpecHash)(bare)); // the ack does not move the spec hash
    strict_1.default.ok((0, index_1.verifyProviderAck)(acked, provider.pub));
    strict_1.default.ok(!(0, index_1.verifyProviderAck)(bare, provider.pub));
});
(0, node_test_1.test)("T3 auditor view of the profile-valid deal (S02) and tamper evidence of its closing record", () => {
    const step = VECTORS.settlementCases.find((c) => c.id === "S02").steps[0];
    strict_1.default.equal((0, index_1.acceptanceSpecHash)(step.spec), step.vr.acceptanceSpecHash);
    const entries = [
        { type: "adp.acceptance_spec", hash: (0, index_1.acceptanceSpecHash)(step.spec) },
        { type: "adp.verification_result", hash: "11".repeat(32) },
        { type: "a2a.artifact", hash: step.vr.deliveryHash },
        { type: "adp.owner_authorization", hash: "22".repeat(32) },
    ];
    const record = (0, index_1.buildDealRecord)(DEAL_ID, entries, "SETTLED", undefined, "legacy-unchecked");
    strict_1.default.equal(record.chainHash, (0, index_1.computeChainHash)(entries));
    for (let i = 0; i < entries.length; i++) {
        const altered = entries.map((e, j) => (j === i ? { ...e, hash: "33".repeat(32) } : e));
        strict_1.default.notEqual((0, index_1.computeChainHash)(altered), record.chainHash);
    }
});
(0, node_test_1.test)("T3 literal: payment-free entry set hashes like the Python reference (T3-15)", () => {
    const sha = (label) => require("node:crypto").createHash("sha256").update(label).digest("hex");
    const entries = [
        { type: "adp.acceptance_spec", hash: sha("t3-spec") },
        { type: "adp.verification_result", hash: sha("t3-vr") },
        { type: "a2a.artifact", hash: sha("t3-delivery") },
        { type: "adp.owner_authorization", hash: sha("t3-auth") },
    ];
    strict_1.default.equal((0, index_1.computeChainHash)(entries), "a404bfef6110025fb1c2863fd9106301aa13b4e2e1a1b07ce8a3dd0096ec9358");
});
