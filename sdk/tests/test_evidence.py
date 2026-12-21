"""Synthetic checks of the public, offline profile."""
import copy
import pytest
from skelo_adp.core.crypto import Keypair
from skelo_adp import profile as oi


@pytest.mark.parametrize("output,expected", [(["A", "B"], "ALLOWED"), (["B", "A"], "DENIED")])
def test_export(output, expected):
    keys = {r: Keypair.generate(r) for r in oi.ROLES}
    p = dict(profile=oi.PROFILE, tenant="test", purpose="authorized-test",
             effect="local-archive", expires=oi.now()+900, version=1, limit=1,
             organizations={r: "synthetic-" + r for r in keys},
             keys={r: k.public_key_b64u for r, k in keys.items()})
    task = dict(operation="sort-unique", input=["B", "A", "B"], dataClass="synthetic")
    q = oi.propose(p, task, keys["requester"])
    h = oi.check_proposal(q, p)
    ack = oi.sign_provider_ack(q["spec"], keys["provider"])
    b = dict(proposal=q, ack=ack, delivery=oi.delivery(h, output, keys["provider"]))
    b["review"] = oi.review(b, p, keys["verifier"])
    receipt = oi.decision(b, p, h, oi.now())
    pkg = dict(bundle=b, receipt=receipt, signature=oi.sign_object(receipt, keys["recorder"]))
    assert oi.verify(pkg, p, h) == expected
    for field in ("receipt", "delivery", "review", "policy", "anchor"):
        x, policy, anchor = copy.deepcopy(pkg), copy.deepcopy(p), h
        if field == "receipt":
            x["receipt"]["action"] = "other"
        elif field == "delivery":
            x["bundle"]["delivery"]["body"]["items"] = ["C"]
        elif field == "review":
            x["bundle"]["review"]["log"]["result"] = "unknown"
        elif field == "policy":
            policy["version"] += 1
        else:
            anchor = "wrong"
        with pytest.raises(oi.Refusal):
            oi.verify(x, policy, anchor)
