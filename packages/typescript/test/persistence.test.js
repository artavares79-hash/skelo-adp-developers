"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
const node_test_1 = require("node:test");
const strict_1 = __importDefault(require("node:assert/strict"));
const node_child_process_1 = require("node:child_process");
const fs = __importStar(require("node:fs"));
const os = __importStar(require("node:os"));
const path = __importStar(require("node:path"));
const index_1 = require("agent-deal-protocol");
const WORKER = path.join(__dirname, "helpers", "ledgerWorker.js");
const DEAL = "3c1f6a52-7d0e-4b8a-9a52-6f2f0b1d7e33", SPEC = "ab".repeat(32);
const tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), "adp-ledger-"));
async function race(db, mode, count) {
    const barrier = path.join(path.dirname(db), `go-${mode}-${Date.now()}`);
    const procs = Array.from({ length: count }, () => {
        const p = (0, node_child_process_1.spawn)(process.execPath, ["--no-warnings", WORKER, mode, db, barrier]);
        let out = "", err = "";
        p.stdout.on("data", (d) => (out += d));
        p.stderr.on("data", (d) => (err += d));
        return new Promise((resolve, reject) => p.on("close", (code) => (code === 0 ? resolve(JSON.parse(out.trim().split("\n").pop())) : reject(new Error(err.slice(-400))))));
    });
    const deadline = Date.now() + 90000;
    while (fs.readdirSync(path.dirname(db)).filter((f) => f.startsWith(path.basename(barrier) + ".ready.")).length < count && Date.now() < deadline)
        await new Promise((r) => setTimeout(r, 50));
    fs.writeFileSync(barrier, "go");
    return Promise.all(procs);
}
(0, node_test_1.test)("state survives a restart (new ledger object on the same file)", () => {
    const db = path.join(tmp(), "s.sqlite3");
    const first = new index_1.PersistentLedger(db);
    first.checkAndRecordNonce(DEAL, "v", "n-1");
    first.markSettled(DEAL, SPEC);
    first.close();
    const second = new index_1.PersistentLedger(db);
    strict_1.default.throws(() => second.checkAndRecordNonce(DEAL, "v", "n-1"), index_1.NonceReplayError);
    strict_1.default.throws(() => second.markSettled(DEAL, SPEC), (e) => e instanceof index_1.AdpError && e.code === "ALREADY_SETTLED");
    strict_1.default.equal(second.isSettled(DEAL, SPEC), true);
});
(0, node_test_1.test)("is a drop-in AdpLedger", () => {
    strict_1.default.ok(new index_1.PersistentLedger(path.join(tmp(), "s.sqlite3")) instanceof index_1.AdpLedger);
});
(0, node_test_1.test)("claim / complete / abandon protocol", () => {
    const ledger = new index_1.PersistentLedger(path.join(tmp(), "s.sqlite3"));
    strict_1.default.equal(ledger.completeRelease(DEAL, SPEC), false);
    ledger.markSettled(DEAL, SPEC);
    strict_1.default.equal(ledger.inDoubt().length, 1);
    strict_1.default.equal(ledger.abandonRelease(DEAL, SPEC, "release not executed"), true);
    ledger.markSettled(DEAL, SPEC); // allowed again only after the explicit abandon
    strict_1.default.equal(ledger.completeRelease(DEAL, SPEC), true);
    strict_1.default.equal(ledger.abandonRelease(DEAL, SPEC), false); // completed releases can never be abandoned
    strict_1.default.throws(() => ledger.markSettled(DEAL, SPEC), (e) => e.code === "ALREADY_SETTLED");
    strict_1.default.equal(ledger.inDoubt().length, 0);
    strict_1.default.ok(ledger.integrityOk());
});
(0, node_test_1.test)("deal-id binding is durable and collisions are detected after a restart", () => {
    const db = path.join(tmp(), "s.sqlite3");
    const a = new index_1.PersistentLedger(db);
    a.bindDealId(DEAL, "req", "prov", SPEC);
    a.close();
    const b = new index_1.PersistentLedger(db);
    b.bindDealId(DEAL, "req", "prov", SPEC); // same tuple: fine
    strict_1.default.throws(() => b.bindDealId(DEAL, "req", "prov", "cd".repeat(32)), (e) => e.code === "DEAL_ID_COLLISION");
});
(0, node_test_1.test)("12 concurrent processes race for one nonce: exactly one wins", async () => {
    const db = path.join(tmp(), "s.sqlite3");
    new index_1.PersistentLedger(db).close();
    const results = await race(db, "nonce", 12);
    strict_1.default.equal(results.filter((r) => r === true).length, 1);
    strict_1.default.equal(results.filter((r) => r === false).length, 11);
});
(0, node_test_1.test)("12 concurrent processes race for one release: exactly one wins", async () => {
    const db = path.join(tmp(), "s.sqlite3");
    new index_1.PersistentLedger(db).close();
    const results = await race(db, "claim", 12);
    strict_1.default.equal(results.filter((r) => r === true).length, 1);
    strict_1.default.equal(results.filter((r) => r === false).length, 11);
});
(0, node_test_1.test)("a process killed right after claiming leaves the deal in doubt and refused", () => {
    const db = path.join(tmp(), "s.sqlite3");
    new index_1.PersistentLedger(db).close();
    (0, node_child_process_1.spawnSync)(process.execPath, ["--no-warnings", WORKER, "claim_then_crash", db, "-"]);
    const after = new index_1.PersistentLedger(db);
    strict_1.default.equal(after.isSettled(DEAL, SPEC), true);
    strict_1.default.throws(() => after.markSettled(DEAL, SPEC), (e) => e.code === "ALREADY_SETTLED");
    strict_1.default.equal(after.inDoubt().length, 1);
});
