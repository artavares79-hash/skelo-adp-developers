"""Signed synthetic workflow. Run each function on its own approved host.

The host constructs its Adapter with trusted inputs as shown in README.md.
Pass only the ID and saved anchor over an authenticated invitation channel.
"""
from skelo_adp import Adapter


def requester_start(mcp: Adapter):
    return mcp.create({"operation":"sort", "input":["B","A"], "dataClass":"synthetic"})


def provider_step(a2a: Adapter, deal_id: str, anchor: str, decide):
    row = a2a.inspect(deal_id, anchor)
    task = row["bundle"]["proposal"]["task"]
    if task != {"operation":"sort", "input":["B","A"], "dataClass":"synthetic"}:
        return "OUT_OF_SCOPE"
    if decide(task) is not True:
        return "NO_CONSENT"
    a2a.accept(deal_id, anchor)
    return a2a.deliver(deal_id, anchor, sorted(task["input"]))


def verifier_step(mcp: Adapter, deal_id: str, anchor: str):
    return mcp.review(deal_id, anchor)["historicalDecision"]


def participant_check(adapter: Adapter, deal_id: str, saved_anchor: str):
    return adapter.export(deal_id, saved_anchor)["historicalDecision"]
