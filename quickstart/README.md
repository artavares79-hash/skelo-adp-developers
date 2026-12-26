# ADP v0.1.2 Quickstart – a payment-free agreement between two AI agents

This folder is a complete, self-contained example of the **Agent Deal Protocol (ADP) v0.1.2**: two agents agree on a job, one delivers, the result is checked, accepted or rejected, and a closing record is written that **anyone can re-verify independently**.

* **No money.** No wallet, no cryptocurrency, no payment API, no AP2, no x402.
* **No network.** Nothing contacts any server (the tests prove it). You do not need an account, an API key or access to any SKELO site.
* **No re-implementation.** The protocol logic is the unmodified ADP reference implementation, vendored in `lib/` (`lib/ORIGIN.json` lists the SHA-256 of every file; a test checks they are byte-identical to the reference).
* **Two languages, one protocol.** Python and Node.js/TypeScript run the same flow, write the same files, and each can verify what the other produced.

## What you need

| | |
|---|---|
| Python | 3.10 or newer, plus the `cryptography` package (`pip install -r python/requirements.txt`) |
| Node.js | 18 or newer – nothing to install (only Node's built-in `crypto`) |

You need only one of the two. Run the commands from this folder.

## Quickstart – Python

```console
$ python python/run_demo.py
$ python python/verify_independent.py out/happy
```

You will see the eight steps of the life cycle, then 14 independent checks ending in:

```
VERDICT: VALID_ACCEPTED  (closing record: SETTLED)
```

Try the other outcomes:

```console
$ python python/run_demo.py --list
$ python python/run_demo.py --scenario reject-wrong-delivery
$ python python/verify_independent.py out/reject-wrong-delivery
```

(`VALID_REJECTED` means: the rejection itself is a correct, verifiable outcome.)

## Quickstart – Node.js / TypeScript

```console
$ node typescript/run_demo.js
$ node typescript/verify_independent.js out-node/happy
```

Cross-check the two implementations – each verifier accepts the other language's files:

```console
$ node typescript/verify_independent.js out/happy
$ python python/verify_independent.py out-node/happy
```

## Run the tests

```console
$ python tests/test_quickstart.py
$ node --test tests/test_quickstart.js
```

The Python suite (27 tests) covers all scenarios, 12 manipulations of a valid exchange, replay attempts, durable state across a restart, the "no network / no payment code" guarantees and library provenance; for every case **both** independent verifiers must reach the same result. The Node suite (15 tests) runs standalone without Python.

## Use the installable packages instead of the bundled copy

The demos use the library copy in `lib/` by default (so they run with nothing installed). The same code runs on the packages built for ADP v0.1.2:

```sh
$ pip install agent-deal-protocol          # Python (needs the `cryptography` package, installed automatically)
$ npm install agent-deal-protocol          # Node.js (no dependencies)
```

Then set `ADP_QUICKSTART_LIB=installed` (for example `set ADP_QUICKSTART_LIB=installed` on Windows, `export ADP_QUICKSTART_LIB=installed` elsewhere) before running any command above. The packages are not published yet; build them locally from `../packages` (see the repository README) and install the wheel and the tarball (`pip install <wheel>`, `npm install <tarball>`). `packages/build_packages.py` proves that the installed packages pass all conformance tests and this quickstart.

## Durable replay protection (optional)

By default the engine keeps nonces and "already released" markers in memory. For anything that restarts or runs in several processes use the durable engine — same decisions, state in a SQLite file:

```console
$ python python/run_demo.py --state-db state.sqlite3
```

Python: `adp.persistence.PersistentSettlementEngine`; Node.js (≥ 22.5): `PersistentLedger`. Both share one schema, so a Python and a Node.js process can guard the same deals. A release is a two-step *claim → complete*: if a process dies in between, the deal stays "in doubt" (refused for everyone, never released twice) until an operator decides.

## What happens, step by step

| # | Who | What | File |
|---|---|---|---|
| 1 | A | Signs a statement of what it authorises (its hash goes into the closing record) | `00_authorization.json` |
| 2 | A | **Freezes the terms before any work**: what counts as success (`hash-equals` a given result hash), who may judge (a designated verifier key), until when, which proofs every verdict must carry (`evidenceRequirements`) – this is the **AcceptanceSpec**, signed by A | `01_proposal.json` |
| 3 | B | Reads the terms and **countersigns exactly these terms** (`providerAck`). A refuses to start without a valid countersignature | `02_agreement.json` |
| 4 | A → B | Sends the task input | `03_input.json` |
| 5 | B → A | Delivers the result | `04_delivery.json` |
| 6 | A's verifier | Re-checks the delivery, writes a check log, signs a **VerificationResult** (`PASS`/`FAIL`) carrying the required **evidence references** (hashes of the delivery and of the check log) | `05_check_log.json`, `06_verification.json` |
| 7 | A | Applies the **release rule** with the reference engine: `ALLOWED` (accept) or `DENIED` (reject). Missing evidence, wrong signer, expired window, replay… are all refused | `07_decision.json` |
| 8 | A | Writes the **DealRecord**: `SETTLED` = successfully released, `REJECTED` = not released. Its entries are hashes of the terms, the verdict, the delivery, the authorisation and the countersignature | `08_record.json` |

In the payment-free profile "released" simply means: the work is proven to meet the agreed terms and may be acted upon (hand over to the next stage, approve, trigger your own business process). ADP itself moves nothing.

## Scenarios

| `--scenario` | What goes wrong | Result |
|---|---|---|
| `happy` | – | accepted, `SETTLED` |
| `reject-wrong-delivery` | B delivers a wrong total | `FAIL` → `DENIED` → `REJECTED` record |
| `missing-evidence` | the verdict lacks the required check-log evidence | release refused, deal stays open, no record |
| `forged-countersignature` | someone else signs B's countersignature | A refuses to start the deal |
| `unauthorized-verifier` | a stranger signs the verification | release refused |
| `expired` | verification after the agreed window | release refused |
| `replay` (Python) | the same verdict is presented again / with a new nonce | both refused (`ValueError`, `AlreadySettled`) |

## Independent verification

`verify_independent.py` / `verify_independent.js` read **only the exchange folder** (no private keys, no contact with the parties) and run 14 checks, e.g. terms unchanged since signing, both signatures valid, verifier authorised by the terms, verdict consistent with the delivery, evidence complete and hash-bound, inside the validity window, release decision consistent, record hash chain intact, record payment-free. Exit code `0` = valid, `1` = invalid. Add `--json` for a machine-readable report.

Try it yourself – change one character in `out/happy/04_delivery.json` (for example `totalCents`) and run the verifier again: it reports `INVALID` and names the failed checks.

> **Trust anchor.** `public_keys.json` lives in the bundle for convenience. In real use get the parties' public keys from a source *you* trust (key directory, earlier contact, signed agent card). ADP deliberately leaves identity outside the protocol; a bundle that vouches for its own keys only proves internal consistency.

## Things to know before you build on this

* **Integers only.** ADP hashes RFC 8785 canonical JSON and rejects floating-point numbers. Use cents or strings for decimals.
* **Evidence entries are `{ "type": <name listed in evidenceRequirements>, "hash": <64 lowercase hex> }`.** v0.1.2 enforces this: a verdict without the required evidence cannot release anything. A `delivery-hash` entry must equal the verified delivery hash.
* **Nothing is transported for you.** ADP defines objects and rules, not messaging. Here the files in the exchange folder stand in for whatever transport you use (HTTP, a queue, A2A, MCP…).
* **`a2a.artifact`** in the record is simply the required entry-type prefix for "the delivered artifact"; no A2A transport is used.
* **Replay protection is per process here.** The reference engine keeps nonces and "already released" state in memory; persist it in your own store.
* **ADP does not judge truth.** It proves *who* said *what* about *which* delivery under *which* pre-agreed terms. A dishonest but authorised verifier is a limit of the trust model, not something the protocol can detect.

## Folder layout

```
python/        run_demo.py, verify_independent.py, common.py, requirements.txt
typescript/    run_demo.js, verify_independent.js, common.js      (plain Node.js, no build step)
lib/           the unmodified ADP v0.1.2 reference implementations (Python adp/, TypeScript dist/ + src/) and ORIGIN.json (provenance + checksums)
tests/         test_quickstart.py, test_quickstart.js
docs/          RESPONSIBILITIES.md (what ADP does vs. what you provide), API-CHEATSHEET.md
out/, out-node/   created when you run the demos
```

Specification: `../spec/ADP-v0.1.2-EN.md` (English, normative). Status: ADP v0.1.2 is a draft specification with a reference implementation; it has not been agreed with third parties. See `docs/RESPONSIBILITIES.md` for what your application must provide.
