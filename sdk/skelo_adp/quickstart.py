"""Offline checks and a non-sensitive enrollment request. No persistent keys."""
import argparse
import json
from . import profile as p
from .core.crypto import Keypair

FORM = ("https://github.com/artavares79-hash/skelo-adp-developers/"
        "issues/new?template=integration-interest.yml")


def self_test():
    keys = {r: Keypair.generate(r) for r in p.ROLES}
    policy = dict(profile=p.PROFILE, tenant="offline", purpose="authorized-test",
                  effect="local-archive", expires=p.now()+900, version=1, limit=2,
                  organizations={r: "synthetic-"+r for r in keys},
                  keys={r: k.public_key_b64u for r,k in keys.items()})
    results = []
    for output, expected in [(["A","B"], "ALLOWED"), (["B","A"], "DENIED")]:
        task = dict(operation="sort", input=["B","A"], dataClass="synthetic")
        proposal = p.propose(policy, task, keys["requester"])
        anchor = p.check_proposal(proposal, policy)
        bundle = dict(proposal=proposal,
                      ack=p.sign_provider_ack(proposal["spec"], keys["provider"]),
                      delivery=p.delivery(anchor, output, keys["provider"]))
        bundle["review"] = p.review(bundle, policy, keys["verifier"])
        receipt = p.decision(bundle, policy, anchor, p.now())
        package = dict(bundle=bundle, receipt=receipt,
                       signature=p.sign_object(receipt, keys["recorder"]))
        decision = p.verify(package, policy, anchor)
        p.need(decision == expected, "UNEXPECTED_DECISION")
        results.append(decision)
        try:
            p.verify(package, policy, "different-anchor")
        except p.Refusal:
            continue
        raise RuntimeError("Incorrect anchor accepted")
    return dict(mode="offline-synthetic", decisions=results,
                wrongAnchorRejected=True, hostedDeal=False, authorized=False)


def test_cli():
    print(json.dumps(self_test(), indent=2))


def request(role, binding, operation):
    p.need(role in ("requester","provider","verifier") and binding in ("mcp","a2a")
           and operation in ("sort","sort-unique"))
    return dict(profile=p.PROFILE, requestedRole=role, transport=binding,
                operation=operation, purpose="authorized-test", dataClass="synthetic",
                effect="local-archive", requestedDealLimit=1, authorized=False)


def enroll_cli():
    parser = argparse.ArgumentParser(description="Prepare an offline evaluation request. No submission.")
    parser.add_argument("--role", required=True, choices=["requester","provider","verifier"])
    parser.add_argument("--binding", choices=["mcp","a2a"], default="mcp")
    parser.add_argument("--operation", choices=["sort","sort-unique"], default="sort")
    a = parser.parse_args()
    print(json.dumps(request(a.role,a.binding,a.operation),indent=2))
    print("Draft only. If you choose to apply, paste the above into the public evaluation form.")
    print("Never post keys, grants, real data or personal details. Use a private verified channel for enrollment.")
    print(FORM)
