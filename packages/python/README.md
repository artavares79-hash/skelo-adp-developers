# agent-deal-protocol (Python) — ADP v0.1.2 reference implementation

The Agent Deal Protocol lets two AI agents agree on a job, deliver, verify and release the follow-up — **payments are optional** — and produces a closing record that anyone can re-verify independently.

```console
$ pip install agent-deal-protocol
```

```python
from adp import models, settlement, dealrecord          # the whole API lives in a few modules
from adp.crypto import Keypair
from adp.canonical import object_hash
```

* `adp.models` — AcceptanceSpec / VerificationResult: build, sign, hash, verify; `sign_provider_ack`, `verify_provider_ack`, `check_evidence_requirements`
* `adp.settlement.SettlementEngine` — the release rule (in memory); `evaluate(..., require_provider_ack=<provider public key>)` enables the payment-free profile
* `adp.persistence.PersistentSettlementEngine` — the same engine with **durable, multi-process-safe** replay / one-time-release state (SQLite, standard library)
* `adp.dealrecord` — closing record and `chainHash`; `adp.state_machine`; `adp.errors`

Needs Python 3.10+ and `cryptography`. No network access, no wallet, no payment code.
Complete working example (two agents, independent verification, Python and Node.js): the `adp-quickstart` folder. Normative text: `ADP-v0.1.2-EN.md`.

Status: **draft specification, alpha reference implementation**; not agreed with third parties.

**License: SKELO ADP Non-Commercial License 1.0 (`LicenseRef-SKELO-NC-1.0`)** - see `LICENSE`. Private and noncommercial use, research, development and testing are free. Any commercial use is prohibited unless the rights holder has given prior express written approval. Approval requests: skelo@iamskelo.com. Source-available, not open source. Rights already granted under MIT (SDK 0.1.0rc2) are unaffected; see `NOTICE`. Hosted service terms: https://iamskelo.com/adp/terms.

Not a payment system: ADP does not move money, custody funds or verify that claims are true.
