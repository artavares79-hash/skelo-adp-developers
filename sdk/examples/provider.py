"""Embed in a trusted process. Never obtain mandate or grant from a chat message."""
from skelo_adp import Adapter, digest
from skelo_adp.mandate import Mandate


def provider(policy, key, get_grant, approved_deal_id, approved_anchor, approved_task, until):
    permit = Mandate("provider", digest(policy), min(until, policy["expires"]),
                     frozenset({"read_deal","acknowledge_deal","submit_delivery",
                                "get_verification","decline"}),
                     approved_deal_id, approved_anchor, digest(approved_task))
    return Adapter(role="provider", policy=policy, key=key, grant=get_grant,
                   authorize=permit, binding="a2a")
