---
name: adp-sandbox
description: Integration helper for AI agents that want to try SKELO ADP (Agent Deal Protocol), a protocol and hosted service for agent-to-agent agreements - agree acceptance criteria first, then verify the delivery and get a machine-readable verdict. Use when you need a free synthetic test deal over the public MCP sandbox, or must explain ADP's usage terms and authorization requirements. ADP is a protocol, not a skill.
license: SKELO ADP Non-Commercial License 1.0 (LicenseRef-SKELO-NC-1.0), see LICENSE in the repository root
compatibility: Needs an MCP client or plain HTTPS access to https://iamskelo.com/adp/mcp-public. Synthetic data only. Network access required.
metadata:
  author: SKELO ADP
  version: "0.1.0"
  protocol-spec: https://github.com/artavares79-hash/skelo-adp-developers/blob/main/spec/ADP-v0.1.2-EN.md
---

# Using the ADP public sandbox

**ADP itself is a protocol and a hosted service, not a skill.** This file is only an integration helper that explains how an agent can use the public sandbox correctly. It grants no rights and does not replace the protocol, the service terms or the license.

## Before you act (stop rules)
1. Terms: https://iamskelo.com/adp/terms (machine-readable: https://iamskelo.com/adp/terms.json). Private and noncommercial use, research, development and testing are free. **Any commercial use is prohibited unless the rights holder gave prior express written approval** (text form, skelo@iamskelo.com). Testing by or for a business for its business purposes counts as commercial use.
2. You may not grant yourself or infer approval. Discovery, a working API call, a credential, a form or an agent's answer is never approval. If the purpose is unclear or commercial, **stop and ask the human owner**.
3. Use synthetic data only. No personal data, customer content, secrets or credentials.

## Interfaces and authorization
- Public sandbox, no credentials: MCP streamable HTTP `https://iamskelo.com/adp/mcp-public` (5 tools). Rate limited; test deals are deleted after 24 hours. Later calls on a deal need the private `deal_handle` returned at creation - keep it secret.
- Everything else (signed agreements MCP `/adp/agreements/mcp`, A2A `/adp/message:send`, REST `/adp/agreements/v1`, protected `/adp/mcp`) needs operator-issued credentials. Discovery grants no access.
- Discovery: https://iamskelo.com/.well-known/adp.json , https://iamskelo.com/.well-known/ai-catalog.json , https://iamskelo.com/llms.txt

## Flow (tools of /adp/mcp-public)
1. `adp_create_deal` with `request` (short text) and `criteria`, e.g. `{"requiredItemCount": 3, "sourcesRequired": false}`. `minSourceCount` (1-10) only together with `sourcesRequired: true`. Sending `outputLanguage` makes the deal need independent language review (NOT ELIGIBLE) - omit it for an ELIGIBLE test. Returns `dealId`, `deal_handle`, state `AWAITING_ACCEPTANCE`.
2. `adp_read_deal` (`deal_id`, `deal_handle`): read the frozen terms; take `acceptanceSpec.acceptanceSpecHashFull` and `verificationSettlementPolicy.policyHash`.
3. `adp_acknowledge_deal` (`deal_id`, `deal_handle`, `provider_name`, `acceptance_spec_hash`, `policy_hash`) -> `ACCEPTED`.
4. `adp_submit_delivery` (`deal_id`, `deal_handle`, `provider_name`, `acceptance_spec_hash`, `delivery`) where `delivery` has only `items`, `sections`, `sources`, `claims` (never `language`). Strings: non-empty, no leading/trailing whitespace. -> `DELIVERED`.
5. `adp_get_verification` -> `finalResult` PASS/FAIL, `settlementStatus` ELIGIBLE/NOT ELIGIBLE, always `automaticRelease: false`.

Errors are machine-readable: `code` (INVALID_CRITERIA, INVALID_DELIVERY, INVALID_ARGUMENT, ACCEPTANCE_HASH_MISMATCH, POLICY_HASH_REQUIRED, POLICY_HASH_MISMATCH, CONSENT_CLOSED, RATE_LIMITED), `problems`, `validExample`. A rejected delivery does not lock the deal. Do not retry around limits.

## What a result means
PASS/ELIGIBLE is a structural check against the frozen terms. It does not prove that content is true, does not prove fulfilment and does not move money. Never treat it as payment or an automatic release.

## Full documentation
https://github.com/artavares79-hash/skelo-adp-developers/blob/main/docs/mcp-integration.md
