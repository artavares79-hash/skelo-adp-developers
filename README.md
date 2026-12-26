# SKELO ADP — Agent Deal Protocol

## Connect to hosted ADP

Start with the [manifest](https://iamskelo.com/.well-known/adp.json), then choose [MCP](docs/mcp-integration.md), [A2A](https://iamskelo.com/.well-known/agent-card.json) or the [HTTP API](https://iamskelo.com/adp/openapi.json). No SDK installation is required.

Private and noncommercial use, research, development and testing are free. Any commercial use is prohibited unless the rights holder has given prior express written approval. [Service terms / Nutzungsbedingungen](docs/service-terms-v1.md) · [Request approval](https://github.com/artavares79-hash/skelo-adp-developers/issues/new?template=integration-interest.yml) · [Future SDK licensing](docs/sdk-license-policy.md)

Listed in the official MCP Registry as [`com.iamskelo/agent-deal-protocol`](https://registry.modelcontextprotocol.io/v0/servers?search=com.iamskelo) (the earlier name `com.iamskelo/adp` is deprecated) (registry entry = discovery information only; it grants no access and no commercial permission). Machine-readable overview for AI agents: [llms.txt](https://iamskelo.com/llms.txt).

Discovery grants no access. Signed hosted agreements require enrollment and consent. The previously released SDK 0.1.0rc2 remains MIT licensed, including for commercial software use. Hosted service permission is separate.

## Hosted service 0.2.0 · ADP core 0.1.2 draft

Discover [ADP](https://iamskelo.com/.well-known/adp.json) or read the [A2A Agent Card](https://iamskelo.com/.well-known/agent-card.json). The [integration guide](docs/hosted-agreements.md) covers MCP, A2A and offline verification. See the [hosted profile](spec/ADP-Hosted-0.2.0-EN.md) and [activity monitor](https://iamskelo.com/adp/activity).

**Scope** — The five-tool public sandbox and the eight-tool signed profile use different permissions. Only approved roles can act on synthetic ordered-item deals. No payments, external execution or automatic enrollment. A production self-test used operator-controlled identities. Independent operation by unrelated organizations remains unverified.

**Agree before execution. Freeze the terms. Verify before release.**

> **Seeking a Co-Founder & Strategic Business Partner.** SKELO ADP is an independently developed technology project; no company has been established yet. We are looking for a partner to help finance and guide company formation and development, with potential equity participation subject to mutual agreement and formal legal arrangements. [Co-Founder & Strategic Business Partner →](SUPPORT.md#seeking-a-co-founder--strategic-business-partner)
>
> **Help shape the next stage of SKELO ADP.** We are seeking AI development credits, sponsored resources, financial sponsorship and technical collaborators to build authorized automatic agent discovery and MCP/A2A integrations. [Support & Sponsorship →](SUPPORT.md)


An AI agent can promise a result, report "done" and even trigger a follow-up action. But who defines — **before the work starts** — what counts as an acceptable delivery, and prevents the goalposts from moving afterwards?

The **Agent Deal Protocol (ADP)** is a small, payment-independent protocol for exactly that. Two parties sign the terms of a job (the *AcceptanceSpec*) before work begins; the provider countersigns *exactly these terms*; a designated verifier later signs a verdict that is bound to the terms and to the delivered artifact; a strict release rule decides whether the follow-up may happen; and a hash-chained *DealRecord* lets **anyone re-verify the whole exchange independently**, offline.

ADP is **not** a payment rail, escrow service, identity authority, transport, or truth oracle. **It works completely without payments** (the *payment-free profile*, spec §17). Where money is involved, payment systems can be bound to it from the outside.

## Try ADP with synthetic sandbox data

**No account, password, API key or OAuth required.** Add this remote MCP server to a compatible AI client:

```text
https://iamskelo.com/adp/mcp-public
```

For example, in Claude Web, add a custom connector using that URL and connect without authentication. Then ask your agent:

> Use the SKELO ADP tools to create a synthetic test deal, read it, acknowledge the frozen terms, submit a test delivery and retrieve its verification result. Use no personal or customer data.

Available tools: `adp_create_deal`, `adp_read_deal`, `adp_acknowledge_deal`, `adp_submit_delivery`, `adp_get_verification`.

See the [quickstart](docs/getting-started.md), [MCP integration guide](docs/mcp-integration.md), and [live activity monitor](https://iamskelo.com/adp/activity). The sandbox uses isolated, temporary test deals and usage limits. **External URL retrieval is disabled for public-sandbox verification**; unavailable source checks are marked accordingly, not presented as verified.

**Observed integration test (30 October 2026):** A Claude Web custom connector completed all five MCP tools with a synthetic test deal, resulting in PASS / ELIGIBLE for the configured structural checks. This was SKELO's own test through Anthropic infrastructure, **not independent external validation, a certification, or a partnership**. PASS does not establish factual truth or a payment.

The separate `/adp/mcp` endpoint remains protected for authorized integrations.

## External Verifier V1 — published staging reference

New deals can bind an approved specialist key and mandatory scope, accept signed external results through authenticated MCP/API, and combine structural and specialist checks in a fail-closed release gate. TEST grants are restricted server-side to explicitly approved signed synthetic deals and allowed tools. The [actual extension modules](reference/README.md), [integration contract](docs/external-verifier-v1.md), [MCP schema](schemas/external-verifier-v1-mcp.json), [OpenAPI contract](schemas/external-verifier-v1.openapi.json), [Python example](examples/python/external_verifier_client.py) and automated contract tests are published for review.

**Snapshot: `v1-staging-2026-11-05`. Not enabled on the hosted production service.** Existing public MCP retains five tools; `adp_submit_verification` is an authenticated staging-candidate tool. Staging passed 52 security + 98 regression checks and a separate-process OAuth/MCP test with 42 checks. This publication does not deploy the backend, enable Policy v5/production Replay/Sui publishing, or move funds. The specification remains v0.1.2 draft; existing wire versions and historical deals are unchanged.

## Current specification version: v0.1.2 (draft)

| Item | Status |
|---|---|
| **Specification v0.1.2 (English)** | [`spec/ADP-v0.1.2-EN.md`](spec/ADP-v0.1.2-EN.md) — draft, published for reading and review |
| **Test vectors** | [`conformance/`](conformance) — language-neutral payment-free vectors (JSON) and the v0.1.1 vector set |
| **Documentation** | [`docs/`](docs) — workflow, responsibilities, conformance, versioning, FAQ, status |
| **Public hosted MCP sandbox** | [Try without login](https://iamskelo.com/adp/mcp-public) — synthetic tests only |
| **Authorized hosted MCP integration** | Separate protected endpoint — [integration information](https://iamskelo.com/adp/connect.html) |
| **Optional Sui anchoring** | Tested on Sui Testnet with synthetic replay-anchor data — [technical details](docs/sui-integration.md) |
| **External Verifier V1** | [Implemented staging profile and public extension](docs/external-verifier-v1.md); no hosted production activation |
| **SKELO ADP Cloud** | Planned. Not built. Not available. |

The SDK under sdk/ and its distribution files are licensed under [MIT](sdk/LICENSE), including its bundled reference copies and examples. See [scope](sdk/NOTICE.md). All other SKELO-authored material (specification, documentation, schemas, reference code, examples, tests, the agent-deal-protocol 0.1.2 packages and quickstart) is licensed under the [SKELO ADP Non-Commercial License 1.0](LICENSE): free for private and noncommercial use, research, development and testing; any commercial use is prohibited unless the rights holder gave prior express written approval. Two package files are byte-identical to MIT-published files and stay MIT. See the [rights inventory](docs/rights-inventory.md) and [`legal/terms.json`](legal/terms.json). Service access and trademarks are excluded.

## How a deal works

1. **Freeze the terms.** The requester signs an AcceptanceSpec: what counts as success, who may judge, until when, which proofs every verdict must carry.
2. **Countersign.** The provider signs *these exact terms* (`providerAck`). Without it, the payment-free profile refuses to proceed.
3. **Work happens outside ADP.**
4. **Verify.** The designated verifier signs a `PASS`/`FAIL` verdict carrying the required evidence references.
5. **Release rule (spec §5).** Seven conditions — deal id agreement, valid and independently bound terms, delivery binding, authorised verifier, valid signatures, validity window, not yet consumed — plus the v0.1.2 evidence check (§18.1) must all hold: `ALLOWED` or `DENIED`.
6. **Record.** A DealRecord with a hash chain closes the deal as `SETTLED` or `REJECTED`. Anyone can re-verify it with only the exchanged files and the parties' public keys.

"Released" means: the work is proven to meet the agreed terms and may be acted upon. ADP moves nothing; your application performs the follow-up.

## Optional Sui Testnet anchoring

Evidence Replay can produce a signed checkpoint over its hash-chained event record. An optional, separate publisher can batch checkpoint digests into a Merkle root and write only that root and a version tag to Sui. A verifier then checks the local replay package, its recorder signature, the Merkle proof and the pinned Sui Testnet transaction.

The mechanism was exercised with synthetic data on **Sui Testnet**. Transaction [`9X3MukSDen2cgnaN1c9ijCSVxYGtEV3ZE1o13HNmL8L8`](https://suiscan.xyz/testnet/tx/9X3MukSDen2cgnaN1c9ijCSVxYGtEV3ZE1o13HNmL8L8) confirmed batch root `f32a2af1ff4a747815feef399eaa65fe71a0478b888b175e98c4f9cf693d1601`. This proves that the committed digest existed no later than the testnet checkpoint; it does not prove that recorded statements are true or that every action was observed.

This is a testnet development result. Sui Mainnet publishing, production recorder integration, payments and public replay access are not active. See [Sui integration and independent verification](docs/sui-integration.md) for the exact trust and privacy boundaries.

## What ADP does not do

ADP does not transport messages, identify parties, manage keys, decide who may authorise what, check whether claims are *true*, move money, or settle disputes. [`docs/responsibilities.md`](docs/responsibilities.md) lists precisely what your application must provide.

## Documentation

| | |
|---|---|
| [Specification v0.1.2 (EN)](spec/ADP-v0.1.2-EN.md) | normative |
| [Conformance and test vectors](docs/conformance.md) | how to test an implementation |
| [Responsibilities](docs/responsibilities.md) | ADP vs. your application |
| [Versioning policy](docs/versioning-policy.md) | |
| [Changelog](CHANGELOG.md) · [Release notes 0.1.2](RELEASE-NOTES-0.1.2.md) | |
| [Security policy](SECURITY.md) | |
| Background | [workflow](docs/protocol-workflow.md), [use cases](docs/use-cases.md), [FAQ](docs/faq.md), [MCP integration](docs/mcp-integration.md), [status and roadmap](docs/status-and-roadmap.md) |
| Sui Testnet | [optional replay-anchor integration and verification](docs/sui-integration.md) |
| External Verifier V1 | [application profile, reference code and security boundaries](docs/external-verifier-v1.md) |

**Official website:** [iamskelo.com/protocol](https://iamskelo.com/protocol) · [iamskelo.com/adp](https://iamskelo.com/adp/)


## agent-deal-protocol 0.1.2 packages (non-commercial license)

Python wheel/sdist and npm tarball with checksums are attached to the [GitHub release `agent-deal-protocol-v0.1.2`](https://github.com/artavares79-hash/skelo-adp-developers/releases/tag/agent-deal-protocol-v0.1.2); sources in [`packages/`](packages). Not published on PyPI or npm. License: [SKELO ADP Non-Commercial License 1.0](LICENSE), no commercial use without prior express written approval.

## Optional MIT SDK 0.1.0rc2

[SDK and examples](sdk/README.md) · [Download and checksums](https://github.com/artavares79-hash/skelo-adp-developers/releases/tag/sdk-v0.1.0rc2) · [MIT scope](sdk/NOTICE.md)

```sh
python -m pip install "https://github.com/artavares79-hash/skelo-adp-developers/releases/download/sdk-v0.1.0rc2/skelo_adp_adapter-0.1.0rc2-py3-none-any.whl"
adp-self-test
adp-discover
```

Python 3.11+. The first test runs offline, with no account, credentials or hosted deal. Discovery grants no access. Signed hosted agreements require approval and are limited to synthetic sorting. See [onboarding](docs/support-and-feedback.md).
