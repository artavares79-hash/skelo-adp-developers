# API cheat sheet (ADP v0.1.2 reference libraries)

Both libraries implement the same protocol; names differ by language convention. Everything below is used by the quickstart – look there for working code.

| Task | Python (`lib/python/adp`) | Node.js / TypeScript (`lib/typescript/dist/src`) |
|---|---|---|
| Hash any JSON (RFC 8785 + SHA-256) | `object_hash(obj)` | `deliveryHashOf(obj)` |
| Key pair | `Keypair.generate(kid)` | (Node `crypto`) → `signObject(obj, kid, seedHex, publicKeyB64u)` |
| Build the terms | `models.build_acceptance_spec(...)` + `models.sign_acceptance_spec(spec, key)` | assemble the object by hand (fields as in `types.ts`), then `signObject(...)` |
| Terms hash | `models.acceptance_spec_hash(spec)` | `acceptanceSpecHash(spec)` |
| Countersign | `models.sign_provider_ack(spec, provider_key)` | `signProviderAck(spec, kid, seedHex, pub)` |
| Check countersignature | `models.verify_provider_ack(spec, provider_pub)` | `verifyProviderAck(spec, providerPub)` |
| Verdict | `models.build_verification_result(...)` + `models.sign_verification_result(vr, key)` | assemble by hand + `signObject(...)` |
| Evidence rule | `models.check_evidence_requirements(spec, vr)` → `None` or a reason | `checkEvidenceRequirements(spec, vr)` → `null` or a reason |
| **Release decision** | `SettlementEngine().evaluate(spec=, issuer_pubkey_b64u=, vr=, bound_acceptance_spec_hash=, actual_delivery_hash=, require_provider_ack=<provider pub>)` → `ALLOWED`/`DENIED`; named exceptions for invalid input; call `mark_consumed(deal_id, spec_hash)` after you really released | `evaluateSettlement({spec, vr, mandateBoundAcceptanceSpecHash, deliveryIsReferenceable, issuerKeyResolver, ledger, requireProviderAck})` → `{decision}`; throws `AdpError` with a `code`; the ledger marks consumption itself |
| Replay protection | engine remembers `(dealId, verifierId, nonce)` – a repeat raises `ValueError` | `ledger.checkAndRecordNonce(dealId, verifierId, nonce)` – a repeat throws `NonceReplayError` |
| Closing record | `dealrecord.build_deal_record(deal_id=, entries=, outcome=)` | `buildDealRecord(dealId, entries, outcome)` |
| Record hash chain | `dealrecord.chain_hash(entries)` | `computeChainHash(entries)` |
| States | `state_machine.Deal(...).transition(...)` | `new DealStateMachine().transitionTo(...)` |

## Named errors (spec §9, plus two you will meet)
`INVALID_SIGNATURE`, `ACCEPTANCE_SPEC_MISMATCH`, `UNAUTHORIZED_VERIFIER`, `DELIVERY_HASH_MISMATCH`, `VERIFICATION_EXPIRED`, `ALREADY_SETTLED`, `DEAL_ID_COLLISION`, `UNKNOWN_DEAL`, `CANONICALIZATION_ERROR` (floats, bad types). Not an error but a decision: `DENIED` – with reason `EVIDENCE_REQUIREMENTS_UNMET: …` when the verdict lacks required evidence, or when the verdict is `FAIL`. A repeated nonce is `ValueError` (Python) / `NonceReplayError` (TypeScript).

## The payment-free profile in two switches
* Pass `require_provider_ack=<provider public key>` / `requireProviderAck`: a valid, agreement-bound countersignature becomes mandatory (missing, forged, from another agreement, or signed by the issuer itself → `INVALID_SIGNATURE`).
* Put `adp.owner_authorization` (the hash of your own signed authorisation statement) into the record instead of an `ap2.*` entry.

Record entry types the library requires: `adp.acceptance_spec`, `adp.verification_result`, `a2a.artifact` (the delivered artifact), and **one** of `ap2.*` / `adp.owner_authorization`. Optional and recommended: `adp.provider_ack`.
