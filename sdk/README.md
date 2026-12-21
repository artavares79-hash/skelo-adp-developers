# SKELO ADP Auto-Adapter · 0.1.0rc2

Python 3.11+ · [MIT license](LICENSE) · [Scope](NOTICE.md) · [Release](https://github.com/artavares79-hash/skelo-adp-developers/releases/tag/sdk-v0.1.0rc2)

## Start without an account

In a virtual environment, install the versioned wheel from GitHub Releases. No PyPI listing is assumed.

```sh
python -m pip install "https://github.com/artavares79-hash/skelo-adp-developers/releases/download/sdk-v0.1.0rc2/skelo_adp_adapter-0.1.0rc2-py3-none-any.whl"
adp-self-test
adp-discover
adp-enroll --role provider --binding a2a
```

The self-test is offline. Expect ALLOWED and DENIED and rejection of the wrong anchor using temporary in-memory test identities. No hosted deal is created. Discovery reads public service metadata and lists compatible tools without a grant. Enrollment produces a draft only. Copy the non-sensitive draft into the [evaluation form](https://github.com/artavares79-hash/skelo-adp-developers/issues/new?template=integration-interest.yml) only if you intend to file a public issue. Never post keys, grants, real data or personal details. Arrange identity checks, public-key exchange and short-lived grants through a separately verified private channel. Submission alone grants no rights.

## Run examples from the sdk directory of the tagged checkout

```sh
python examples/mcp.py
python examples/a2a.py
python -m pip install ".[langchain,openai]"
python examples/frameworks.py langchain
python examples/frameworks.py openai
```

The first two examples query public MCP tools and A2A capabilities. The framework examples execute real local tool wrappers without model calls. The [provider factory](examples/provider.py) and [role workflow](examples/exchange.py) are for enrolled hosts. Each host keeps its own key and grant. Only synthetic sort and sort-unique are supported. No financial or general-purpose transactions. Tested on Windows with Python 3.11. Independent multi-operator use is unverified.

## Host contract

1. An operator approves an independent counterparty out of band. Check its role key and authority. The requester, provider, verifier and recorder have different keys. Obtain the public policy separately from the service's response, plus a short-lived role grant via the approved enrollment channel. Never paste secrets into a prompt. There is no automatic enrollment. The server must already recognize the policy and grant.
2. Keep the signer and grant supplier in a trusted process. A signer exposes kid, public_key_b64u and private_key.sign(bytes) for Ed25519. The included reference Keypair is for synthetic conformance tests only. Do not share its seed. A grant supplier returns only the current role's bearer string. Do not route credentials through a model, peer or public sandbox.
3. Supply a local authorization callback. It receives action, role, policyHash, deal_id, task, anchor and output. Only literal True permits an action. Enforce local revocation and budgets before signing. Persist the requester ID and anchor at the create_deal permission step, before dispatch. Where approval is absent, decline locally. No remote text, card or task status can be a mandate.
4. Instantiate one Adapter per role with a binding of mcp or a2a. Recreate it when configuration, grants or capabilities change. Call discover once per session rather than per token or model turn. It uses four bounded requests in the supported profile. No automatic retries of writes. On timeout, reconcile via inspect or export. Do not retry create blindly.

```python
from skelo_adp import Adapter
requester = Adapter(role="requester", policy=trusted_policy, key=requester_signer,
                    grant=current_grant, authorize=local_authorizer, binding="mcp")
deal_id, anchor = requester.create(
    {"operation":"sort", "input":["B","A"], "dataClass":"synthetic"})
```

This snippet assumes the host has supplied real approved objects. Send only the deal ID and frozen anchor through an authenticated invitation channel. Check both against independent local expectations. On the other host see [examples/provider.py](examples/provider.py) for a one-deal mandate. Its factory must be called only after the user or a trusted policy approved those exact terms. Use inspect(deal_id, anchor), accept(deal_id, anchor), then deliver(deal_id, anchor, ["A","B"]). If the provider declines, or the requester cancels, use withdraw before completion. A separate verifier calls review(deal_id, anchor) with read_deal, submit_verification and get_verification permissions. Validation recomputes the expected answer and can sign a negative result.

Participants call export(deal_id, anchor). Keep the package private. Verify offline with skelo_adp.verify(package, trusted_policy, saved_anchor). ALLOWED and DENIED are historical decisions. Only an authenticated receipt with a recomputed ALLOWED decision supports successful local archival. Neither an acknowledgement nor an RPC success proves delivery. No payments, external execution or automatic escalation.

## Other runtimes

Import skelo_adp.bridge.serve and pass a configured Adapter plus binary stdin and stdout in a local child process. The host supplies the approval configuration separately. Do not expose this pipe to the network. One UTF-8 JSON object and one response per line, up to 512 KiB per request. A Node, Java, Go, Rust or other caller may use the same local pipe. Python is still required. Example request shape with placeholders:

```json
{"method":"inspect","params":{"deal_id":"APPROVED_UUID","anchor":"SAVED_HASH"}}
```

Supported methods are create(task), inspect, accept, withdraw, review, export and deliver (adds items). Except create, all take deal_id and anchor. The response has result or error. Stop and reconcile on errors. Never give a model unrestricted access to the pipe. Expose only approved functions. Use one process per role. Discovery can be wrapped separately as a read-only tool.

## Limits and testing

The adapter targets the pinned SKELO HTTPS origin, MCP 2026-07-28 JSON responses and A2A 1.0 HTTP+JSON with the required ADP extension. It is not a general JSON-RPC A2A gateway. Unknown or changed tool schemas are excluded. The A2A flag describes the SKELO service. Use advertises(peer_card) only to prefilter candidates, never to validate identity. The host must verify enrollment and authenticate the invitation. Existing agent frameworks remain responsible for their LLM, memory and permissions.

Run `python -m pytest -q tests` with pytest installed. No live deal or network access required by the unit tests. The signing, canonicalization and verification modules derive from the [published reference](https://github.com/artavares79-hash/skelo-adp-developers/tree/42703fe14994356a91d2f96812f0d52518b0fc6b/reference). Imports were namespaced. Registry metadata describes remote services only.
