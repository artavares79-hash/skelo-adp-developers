# Changelog

## Discovery cards and skill - 2026-12-27

- MCP Server Card (SEP-2127, schema-valid) at `https://iamskelo.com/adp/mcp-public/server-card` and AI Catalog (spec 0.9 release candidate) at `https://iamskelo.com/.well-known/ai-catalog.json`, linked from `/.well-known/adp.json` and `llms.txt`. Terms are carried via the catalog Policy URLs extension.
- `skills/adp-sandbox/SKILL.md`: integration helper for agents (ADP itself is a protocol, not a skill). `tools/discovery_check.py` checks all discovery documents against each other and the official schema.
- IndexNow key published for URL submissions. No license or access change.

## Discovery update — 2026-12-26 (2)

- MCP Registry: renamed to `com.iamskelo/agent-deal-protocol` 0.2.1 (same remote endpoint); the earlier `com.iamskelo/adp` entries are marked deprecated (no duplicate active entry).
- Public `llms.txt`, `robots.txt` (keeps API/credentialed paths disallowed) and a sitemap that adds the ADP pages; canonical URL, description and JSON-LD on the connect page.

## Discovery metadata — 2026-12-26

- Published in the official MCP Registry as `com.iamskelo/adp` 0.2.0 (domain-verified via `/.well-known/mcp-registry-auth`; remote `https://iamskelo.com/adp/mcp-public`). `server.json` added. Repository description, homepage and topics updated. No listing grants access or commercial permission.

## License policy 1.1 and agent-deal-protocol 0.1.2 packages — 2026-12-26

- New license policy: private and noncommercial use, research, development and testing are free; any commercial use is prohibited unless the rights holder gave prior express written approval. New SKELO-owned material is licensed under the SKELO ADP Non-Commercial License 1.0 (`LicenseRef-SKELO-NC-1.0`, [LICENSE](LICENSE), [DE](LICENSE.de.md)). This is not an open-source license.
- Rights already granted are unchanged: SDK 0.1.0rc2 (`sdk/`) and four byte-identical files remain MIT, including commercial use; third-party licenses are unaffected. Per-file [rights inventory](docs/rights-inventory.md), [`REUSE.toml`](REUSE.toml) and machine-readable [`legal/terms.json`](legal/terms.json) added.
- Hosted service terms v1.1 (EN/DE) with the same rule; also served at https://iamskelo.com/adp/terms and as JSON at https://iamskelo.com/adp/terms.json and in the discovery manifest. Business evaluation, development or testing for business purposes counts as commercial use.
- Packages `agent-deal-protocol` 0.1.2 (Python wheel/sdist, npm tarball) with quickstart added under `packages/` and `quickstart/`; distributed via GitHub release only, not PyPI or npm. `tools/license_consistency.py` checks license statements across repository, packages and live discovery.

## Hosted service 0.2.0 update: ADP v0.1.2 library, MCP schema corrections — 2026-12-26

- The hosted sandbox and its verification now run on the v0.1.2 reference library (hardened build; strict evidence rules, spec §4.7). Verdict evidence now carries the hashes the agreed terms require. Specification text, signed wire versions and existing deals are unchanged. The core specification remains a draft.
- The five public MCP tools now publish a schema that matches the server validation: exact field names, bounds (`minItems`/`maxItems`/`maxLength`), `additionalProperties: false`, trimmed non-empty strings, and the rule that `minSourceCount` (1 to 10) is only allowed together with `sourcesRequired: true`.
- Rejected calls are machine-readable: `adp_create_deal` returns `INVALID_CRITERIA`, `adp_submit_delivery` returns `INVALID_DELIVERY`, each with a `problems` list (field and rule) and a `validExample`; `adp_acknowledge_deal` errors carry a code (`ACCEPTANCE_HASH_MISMATCH`, `POLICY_HASH_REQUIRED`, `POLICY_HASH_MISMATCH`, `CONSENT_CLOSED`); a missing or malformed `deal_id` returns `INVALID_ARGUMENT`. No validation rule was relaxed; unknown fields are still rejected, not silently dropped.
- A delivery contains only `items`, `sections`, `sources`, `claims`. Its language is taken from the deal's `criteria.outputLanguage` and must not be sent. A deal with `outputLanguage` ends `PASS_WITH_UNVERIFIABLE_CLAIMS` / `NOT ELIGIBLE` because language is not machine-verifiable.
- No SDK is released with this update and no licence changed.

## Hosted use policy 1.0 — 2026-12-21

Prioritize hosted interfaces and publish service terms and machine-readable access information. Existing MIT grants remain unchanged. Future restricted SDK material must be explicitly identified. No SDK release or relicensing of existing code.

## SDK 0.1.0rc2 — 2026-12-21

Add the MIT-licensed SDK, offline receipt checks, enrollment drafts, MCP and A2A discovery, and optional LangChain and OpenAI Agents examples. The core draft and existing service permissions are unchanged.

## Hosted service 0.2.0 — 2026-12-21

- Publish the ADP manifest, Agent Card, OpenAPI and MCP contracts plus a local signed-receipt checker. Core draft remains 0.1.2.
- Introduce consent-bound synthetic ordered items via MCP, HTTP+JSON A2A and authenticated REST.
- Scope sandbox access to its owner or private handle. Require explicit terms and restrict claim evidence. Earlier records without owner binding may be inaccessible.
- Show delayed sandbox totals and grouped refusals. Unavailable incident counts remain unknown. No payment or production business action is enabled.

Changes to the specification. Versioning rules: [`docs/versioning-policy.md`](docs/versioning-policy.md).

## External Verifier V1 application snapshot — 2026-11-05

- Publish actual tested application modules, selected existing crypto/binding primitives, host contracts and portable contract tests. This does not claim full core-v0.1.2 reference conformance.
- New-deal approved verifier/scope binding, signed external results/evidence, fail-closed combined gate, immutable conflict history and replay protection.
- Server-side TEST grant profiles and tool/deal/hash allowlists; direct REST denied; one-use scoped internal MCP bridge.
- Exact candidate MCP/OpenAPI contracts and safe Python client example. Hosted production remains unchanged; public sandbox still has five tools.
- Specification and signed wire versions remain unchanged. Production Policy v5, Evidence Replay, Sui publishing and payments are not enabled. No existing deals are migrated.

## [0.1.2] - draft
- First **English normative text** (`spec/ADP-v0.1.2-EN.md`), consolidating v0.1.1 and the v0.1.2 changes. No semantic change relative to v0.1.1; all example hashes and signatures are byte-identical to the German source.
- **Evidence enforcement** made enforceable (§4.7 / §18.1): missing or malformed required evidence yields `DENIED` with reason `EVIDENCE_REQUIREMENTS_UNMET`. *Potentially breaking for callers that signed verdicts without evidence.*
- **Payment-free profile** `adp-payment-free` (§17): mandatory valid provider countersignature; `adp.owner_authorization` record entry as an alternative to `ap2.*`. A validator policy, not a wire field.
- Neutral wording: payments are optional bindings, not a prerequisite.
- Responsibilities of integrators (§19) and implementation notes (§20).
- Language-neutral payment-free test vectors (`conformance/t3-payment-free-vectors.json`).

## [0.1.1]
Frozen v0.1.1 specification with the v0.1 errata and 14 conformance vectors (German text).
