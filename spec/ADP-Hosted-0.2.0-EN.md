# ADP hosted profile 0.2.0

This constrained profile extends the 0.1.2 draft. Its identifier is `urn:skelo:adp:ordered-items:1`. Implementations must reject unknown profiles. The [reference algorithm](../reference/ordered_items.py) defines exact signed objects and the canonical hash inputs. The [OpenAPI document](../schemas/hosted-0.2.openapi.json) describes transport envelopes. Inner objects require the profile checks below.

1. Independently approve the tenant, role organizations, four distinct Ed25519 public keys, version, expiry and limit. Require purpose `authorized-test` and effect `local-archive`. Labels alone cannot establish independence.
2. The requester signs a specification binding a UUIDv4 deal, the policy digest, designated verifier and the task digest. Validity is a half-open interval of at most 1800 seconds within the mandate. Keep the acceptance hash locally.
3. Task fields are `operation`, `input` and `dataClass`. Only synthetic data and operations `sort` or `sort-unique` are permitted. Arrays contain 1–64 printable strings of 1–100 characters without surrounding whitespace. Sort by Unicode code point, with exact deduplication only for sort-unique.
4. The provider checks terms against its own policy before countersigning the unsigned specification and signing delivery bound to the acceptance hash. Decline or cancel before commitment where allowed. A refusal never authorizes an action.
5. The verifier checks the signatures, recomputes expected output and signs a verdict including nonce, time, delivery digest and evidence references. A repeated identical accepted review is idempotent. Reject conflicting data and invalid bindings.
6. Recompute the decision, record and bundle digest. Check the recorder signature against the separately trusted policy. Only a consistent positive decision permits local archival. A valid negative receipt still denies release. Historical integrity cannot prove current authorization, independent control, trusted wall time or absence of omitted records.

See [integration](../docs/hosted-agreements.md) for discovery and transport.
