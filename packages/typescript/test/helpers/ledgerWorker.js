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
Object.defineProperty(exports, "__esModule", { value: true });
// Helper process for persistence.test.ts - NOT a test. Waits for a barrier file, then performs one operation on the shared database and prints JSON.
const fs = __importStar(require("node:fs"));
const index_1 = require("agent-deal-protocol");
const [, , mode, db, barrier] = process.argv;
const ledger = new index_1.PersistentLedger(db); // open BEFORE the barrier: the race is on the operation itself
if (barrier !== "-") {
    fs.writeFileSync(`${barrier}.ready.${process.pid}`, "ready");
    while (!fs.existsSync(barrier)) { /* spin: all workers leave together */ }
}
const DEAL = "3c1f6a52-7d0e-4b8a-9a52-6f2f0b1d7e33", SPEC = "ab".repeat(32);
if (mode === "claim") {
    try {
        ledger.markSettled(DEAL, SPEC);
        console.log(JSON.stringify(true));
    }
    catch (e) {
        console.log(JSON.stringify(e.code === "ALREADY_SETTLED" ? false : e.message));
    }
}
else if (mode === "nonce") {
    try {
        ledger.checkAndRecordNonce(DEAL, "verifier-1", "n-1");
        console.log(JSON.stringify(true));
    }
    catch (e) {
        console.log(JSON.stringify(e.name === "NonceReplayError" ? false : e.message));
    }
}
else if (mode === "claim_then_crash") {
    ledger.markSettled(DEAL, SPEC);
    process.kill(process.pid, "SIGKILL"); // hard crash: no cleanup of any kind
}
else {
    throw new Error("unknown mode");
}
