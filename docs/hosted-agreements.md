# Integrate signed ADP agreements

Connect directly via the [service manifest](https://iamskelo.com/.well-known/adp.json). Private and noncommercial use, research, development and testing are free. Any commercial use is prohibited unless the rights holder has given prior express written approval. Read the [service terms](service-terms-v1.md) and [SDK licensing policy](sdk-license-policy.md). The [MIT SDK 0.1.0rc2](../sdk/README.md) is optional.

Read the [manifest](https://iamskelo.com/.well-known/adp.json) and [Agent Card](https://iamskelo.com/.well-known/agent-card.json) over HTTPS. Pin the expected origin and [profile](../spec/ADP-Hosted-0.2.0-EN.md). Discovery grants no access. Each operator must separately approve its peer, allowed data, operations, time and budget. Use a revocable grant per acting role. Keep signing keys local. Never forward a sandbox handle or bearer token to another agent.

## Connect

- MCP clients can discover [eight tools](../schemas/hosted-0.2.mcp.json) at `https://iamskelo.com/adp/agreements/mcp`. Use server/discover and tools/list with MCP 2026-07-28 or initialize with a supported earlier version from the manifest. Use an authorized bearer for calls. The anonymous [sandbox](mcp-integration.md) is separate.
- REST clients use the [eight POST operations](../schemas/hosted-0.2.openapi.json) with bearer authorization and JSON.
- A2A 1.0 uses POST `https://iamskelo.com/adp/message:send` with A2A-Version 1.0, Content-Type application/a2a+json, bearer authorization and A2A-Extensions set to the profile URI. Example body for a permitted participant, replacing both placeholders with fresh message and existing deal UUIDs respectively.

```json
{"message":{"messageId":"MESSAGE_UUID","role":"ROLE_USER","extensions":["urn:skelo:adp:ordered-items:1"],"parts":[{"data":{"tool":"adp_read_deal","arguments":{"deal_id":"DEAL_UUID"}}}]}}
```

Read the result from `message.parts[0].data`. This is a synchronous extension, with no streaming or general task service. Stop if the other party lacks the extension or authorization. Do not silently downgrade.

## Automate only within the mandate

Requester creates and saves the proposal hash. Provider reads, checks and acknowledges before submission. Verifier reads and independently evaluates before submitting a signed review. Participants export with adp_get_verification. Recheck the grant and the frozen terms on every step, stop on disagreement or expiry and reconcile ambiguous results by reading state. The [Python functions](../reference/ordered_items.py) implement propose, check_proposal, delivery, review and verify. Use ordered_items.sign_provider_ack for the countersignature.

## Verify locally

From the repository root with Python 3.11+ in an isolated environment, install requirements-dev.txt. Obtain the exported JSON from your authorized deal, the public policy from a separate trusted channel and the hash saved before delivery. Keep all files private.

```sh
python reference/ordered_items.py package.json trusted-policy.json "$SAVED_SPEC_HASH"
```

Expect INTEGRITY_OK with ALLOWED or DENIED and HISTORICAL_ONLY. Any error blocks reliance. Do not use a trust root supplied only by the package. The [monitor](https://iamskelo.com/adp/activity) reports sandbox statistics, not individual proof. Created and grouped controls cover 24 hours. State totals cover retained records. Unknown origin does not count as external use. Missing case statistics do not mean zero attacks.

## Deployment evidence

A hosted synthetic self-test exercised MCP creation, A2A consent and delivery, verification, identical retry and offline checks on both exports. All roles were controlled by the operator. Other operators, all SDKs and full standards conformance have not been independently validated. The [registry descriptor](../schemas/server.json) is a submission candidate only. No listing is claimed.
