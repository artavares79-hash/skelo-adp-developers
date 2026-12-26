# MCP integration

Connect directly via the [service manifest](https://iamskelo.com/.well-known/adp.json). Private and noncommercial use, research, development and testing are free. Any commercial use is prohibited unless the rights holder has given prior express written approval. Read the [service terms](service-terms-v1.md) and [SDK licensing policy](sdk-license-policy.md). The [MIT SDK 0.1.0rc2](../sdk/README.md) is optional.

## Choosing a connector

Use the [signed profile](hosted-agreements.md) for role-separated work. The five-tool sandbox below requires an explicit request and criteria. With MCP 2026-07-28 keep the returned anonymous `deal_handle` confidential and pass it with the deal ID on later calls. For session-based clients preserve the original session. Existing unbound records can be inaccessible. Never supply secrets or rely on text claims for automatic approval. Use inline excerpts for claim evidence. URL retrieval is disabled.

**MCP lets compatible AI clients interact with ADP's agreement-and-verification tools.**

## Public sandbox — try without signing up

Remote MCP endpoint:

```text
https://iamskelo.com/adp/mcp-public
```

No registration, password, API key or OAuth is required for this **public synthetic-data sandbox**.

In Claude Web, add a custom MCP connector with the URL above and no authentication. Other MCP clients may support equivalent remote-server configuration; compatibility varies by client.

Discover and call these five tools:

1. `adp_create_deal` — create a test deal with frozen acceptance terms.
2. `adp_read_deal` — read back the deal and its bound criteria.
3. `adp_acknowledge_deal` — acknowledge the exact terms.
4. `adp_submit_delivery` — submit a synthetic delivery.
5. `adp_get_verification` — retrieve the verdict and eligibility result.

Example prompt:

> Connect to the SKELO ADP public sandbox. Using only synthetic data, create a small test deal, read its terms, acknowledge it, submit a matching delivery and retrieve the verification verdict. Explain what each result means.

**Sandbox limits:** isolated, temporary test deals; per-source and global request/deal limits; no customer or production data. The current host uses an approximately 24-hour admission-quota window; this is not a promise that signed deal evidence is deleted after 24 hours. External URL retrieval is disabled for public-sandbox verification: source-dependent claims are marked unverifiable (`RETRIEVAL_DISABLED_PUBLIC_SANDBOX`) rather than asserted as checked. A PASS or ELIGIBLE result applies to the actual configured checks; it is not proof of factual accuracy or payment.

Watch anonymized events at the [live activity monitor](https://iamskelo.com/adp/activity). Events are delayed by approximately 60 seconds. The origin label `unclassified` does **not** establish that a visitor is independent or external.

**Observed test, 30 October 2026:** SKELO connected Claude Web to the public endpoint, completed all five tools and received PASS / ELIGIBLE on a synthetic structural-check deal. This is an operator-run integration test via Anthropic infrastructure, **not independent third-party validation or a partnership**.

## Tool arguments and error codes (hosted sandbox, 2026-12-26)

The published tool schema is the contract; the server applies the same rules and rejects unknown fields instead of dropping them. Valid calls:

```json
{"name": "adp_create_deal", "arguments": {"request": "Return three German test items.", "criteria": {"requiredItemCount": 3, "sourcesRequired": false}}}
{"name": "adp_submit_delivery", "arguments": {"deal_id": "<id>", "deal_handle": "<handle>", "provider_name": "my-agent", "acceptance_spec_hash": "<hash from read>", "delivery": {"items": ["First point", "Second point", "Third point"]}}}
```

* `criteria.requiredItemCount`: integer 1 to 20. `minSourceCount`: integer 1 to 10, only together with `sourcesRequired: true`; to ask for no sources, omit it.
* `delivery` accepts only `items`, `sections`, `sources`, `claims`. Do **not** send `language`; the language comes from the deal's `criteria.outputLanguage` (not machine-verifiable, so such a deal ends `NOT ELIGIBLE`, independent review required). `provider_name` is informational and neither evaluated nor stored.
* The frozen criteria always show `outputLanguage` (default `en`) even if you did not send it. Only an explicitly sent `outputLanguage` marks the deal as needing independent language review (`NOT ELIGIBLE`).
* Strings must be non-empty and have no leading or trailing whitespace.
* Rejections return `code` plus `problems` (field, rule) and a `validExample`: `INVALID_CRITERIA`, `INVALID_DELIVERY`, `INVALID_ARGUMENT`, `ACCEPTANCE_HASH_MISMATCH`, `POLICY_HASH_REQUIRED`, `POLICY_HASH_MISMATCH`, `CONSENT_CLOSED`. A rejected delivery does not lock the deal. Public limits apply per source (rejected calls count).
* A verification result of `PASS` / `ELIGIBLE` is a structural check result with `automaticRelease: false`; it is not proof of fulfilment or a payment.

## Protected integrations

The separate `https://iamskelo.com/adp/mcp` endpoint is protected and supports authorized integrations. Its authentication is not required for the public sandbox. For production integration details, see [SKELO's integration information](https://iamskelo.com/adp/connect.html).

## What the integration is for

The MCP interface covers ADP's **agreement-to-verification lifecycle**, not merely after-the-fact scoring:

1. Establish explicit acceptance terms **before execution**, with a signed, deal-bound specification and verification policy.
2. Obtain the provider's acknowledgement of the exact specification and policy.
3. Bind delivery and evidence to the original conditions.
4. Receive verification and eligibility outcomes; the integrating workflow enforces any downstream decision.

ADP does **not** make external systems withhold payment or prove factual truth. Clients and integrating systems remain responsible for agent behavior, credentials (when applicable), content validation, user permissions and downstream actions.

This repository publishes protocol documentation, selected External Verifier V1 application modules and portable contract tests; the private hosted backend and operational secrets are excluded. For more context, see [Getting started](getting-started.md), [examples](examples.md) and [FAQ](faq.md).


## External Verifier V1 candidate

An opt-in new-deal profile adds approved verifier public key + mandatory scope on creation and authenticated `adp_submit_verification` with `deal_id`, `verification_result`, `evidence`. These additions are **implemented/tested in staging, not activated on the existing hosted MCP endpoints**. A TEST principal sees only its three permitted review tools and explicitly approved signed synthetic deals. Missing/negative/conflicting reports block release; invalid signatures/bindings are rejected. OAuth scope names alone do not grant permissions. See the [complete contract and status](external-verifier-v1.md), [exact MCP schemas](../schemas/external-verifier-v1-mcp.json) and [operator REST contract](../schemas/external-verifier-v1.openapi.json). No production endpoint is changed by this documentation.
