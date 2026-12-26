# agent-deal-protocol (Node.js / TypeScript) — ADP v0.1.2 reference implementation

The Agent Deal Protocol lets two AI agents agree on a job, deliver, verify and release the follow-up — **payments are optional** — and produces a closing record that anyone can re-verify independently.

```console
$ npm install agent-deal-protocol
```

```js
const adp = require("agent-deal-protocol");         // TypeScript: import * as adp from "agent-deal-protocol";
adp.acceptanceSpecHash(spec);                        // RFC 8785 canonical JSON + SHA-256
adp.evaluateSettlement({ spec, vr, mandateBoundAcceptanceSpecHash, deliveryIsReferenceable, issuerKeyResolver, ledger, requireProviderAck });
adp.buildDealRecord(dealId, entries, "SETTLED");
```

* signing/hashing: `signObject`, `signProviderAck`, `verifyProviderAck`, `acceptanceSpecHash`, `verificationResultHash`, `deliveryHashOf`, `checkEvidenceRequirements`
* release rule: `evaluateSettlement` with an `AdpLedger` (in memory) or **`PersistentLedger`** (durable, multi-process-safe SQLite; needs Node ≥ 22.5, loaded lazily — the rest works on Node 18+)
* records and state: `buildDealRecord`, `computeChainHash`, `DealStateMachine`; errors: `AdpError` (nine codes)

Only Node's built-in modules are used at runtime. No network access, no wallet, no payment code.
Complete working example: the `adp-quickstart` folder. Normative text: `ADP-v0.1.2-EN.md`.

Status: **draft specification, alpha reference implementation**; not agreed with third parties.

**License: SKELO ADP Non-Commercial License 1.0 (`LicenseRef-SKELO-NC-1.0`)** - see `LICENSE`. Private and noncommercial use, research, development and testing are free. Any commercial use is prohibited unless the rights holder has given prior express written approval. Approval requests: skelo@iamskelo.com. Source-available, not open source. Rights already granted under MIT (SDK 0.1.0rc2) are unaffected; see `NOTICE`. Hosted service terms: https://iamskelo.com/adp/terms.

Not a payment system: ADP does not move money, custody funds or verify that claims are true.
