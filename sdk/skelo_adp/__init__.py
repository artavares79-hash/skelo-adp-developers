"""An agent host controls all credentials, mandates and policy decisions."""
import copy
import re
import uuid
from . import profile as p
from .transport import discover, advertises, invoke
from .profile import need, Refusal, verify, PROFILE, digest

ROLES = {
    "requester":{"create_deal","cancel"},
    "provider":{"acknowledge_deal","submit_delivery","decline"},
    "verifier":{"submit_verification"},
}


class Adapter:
    def __init__(self, *, role, policy, key, grant, authorize, binding="mcp"):
        p.check_policy(policy)
        need(role in ROLES and key.kid == role and
             key.public_key_b64u == policy["keys"][role], "ROLE_KEY")
        need(callable(authorize) and callable(grant) and binding in ("mcp","a2a"))
        self._role, self._policy, self._key = role, copy.deepcopy(policy), key
        self._grant, self._authorize, self._binding = grant, authorize, binding
        self._caps = discover()
        need(self._caps["a2a"] if binding == "a2a" else bool(self._caps["mcpTools"]),
             "NO_COMPATIBLE_BINDING")

    def _permit(self, action, deal_id, task=None, anchor=None, output=None):
        need(action in ROLES[self._role] | {"read_deal","get_verification"}, "ROLE")
        need(str(uuid.UUID(deal_id)) == deal_id and p.now() < self._policy["expires"], "MANDATE")
        if self._binding == "mcp":
            need("adp_"+action in self._caps["mcpTools"], "TOOL_UNAVAILABLE")
        if task is not None:
            p.check_task(task)
            need(task["operation"] in self._caps["operations"], "OUT_OF_SCOPE")
        request = dict(action=action, role=self._role, policyHash=digest(self._policy),
                       deal_id=deal_id, task=task, anchor=anchor, output=output)
        need(self._authorize(copy.deepcopy(request)) is True, "CONSENT_REQUIRED")

    def _call(self, action, **args):
        token = self._grant()
        need(type(token) is str and re.fullmatch(r"[A-Za-z0-9._~-]{32,256}",token), "GRANT")
        return invoke(self._binding, "adp_"+action, args, token)

    def create(self, task):
        task = copy.deepcopy(task)
        i = str(uuid.uuid4())
        start = p.now()
        end = min(start+900, self._policy["expires"])
        spec = p.unsigned(self._policy,task,i,start,end)
        anchor = p.m.acceptance_spec_hash(spec)
        self._permit("create_deal",i,task,anchor)
        q = dict(task=task,start=start,end=end,spec=p.m.sign_acceptance_spec(spec,self._key))
        need(p.check_proposal(q,self._policy) == anchor)
        result = self._call("create_deal",proposal=q)
        need(result.get("deal_id") == i and result.get("state") == "created","CREATE_FAILED")
        return i, anchor

    def inspect(self, deal_id, anchor):
        self._permit("read_deal",deal_id,anchor=anchor)
        row = self._call("read_deal",deal_id=deal_id)
        q = row["bundle"]["proposal"]
        need(row["deal_id"] == q["spec"]["dealId"] == deal_id and
             row["anchor"] == p.check_proposal(q,self._policy) == anchor,"BINDING")
        need(q["start"] <= p.now() < q["end"],"EXPIRED")
        return row

    def _step(self, action, deal_id, anchor, output=None):
        need(action in ROLES[self._role], "ROLE")
        row = self.inspect(deal_id,anchor)
        b = row["bundle"]
        q = b["proposal"]
        expected = {"acknowledge_deal":"created","submit_delivery":"running",
                    "submit_verification":"delivered"}
        need(row["state"] in ("created","running","delivered") and
             row["state"] == expected.get(action,row["state"]), "STATE")
        output = copy.deepcopy(output)
        if action == "submit_delivery":
            p.items(output)
            p.exact(b["ack"],"kid sig")
            p.signature({k:v for k,v in q["spec"].items() if k != "signature"},
                        {"alg":"EdDSA",**b["ack"]},"provider",self._policy)
        if action == "submit_verification":
            p.check_delivery(b,self._policy,anchor)
            output = b["delivery"]["body"]["items"]
        self._permit(action,deal_id,q["task"],anchor,output)
        need(q["start"] <= p.now() < q["end"],"EXPIRED")
        args = dict(deal_id=deal_id)
        if action == "acknowledge_deal":
            args["ack"] = p.sign_provider_ack(q["spec"],self._key)
        elif action == "submit_delivery":
            args["delivery"] = p.delivery(anchor,output,self._key)
        elif action == "submit_verification":
            args["review"] = p.review(b,self._policy,self._key)
        result = self._call(action,**args)
        need(result.get("deal_id") == deal_id, "BINDING")
        state = {"acknowledge_deal":"running","submit_delivery":"delivered",
                 "decline":"cancelled","cancel":"cancelled"}.get(action)
        if state is None:
            return self.export(deal_id,anchor)
        need(result.get("state") == state, "STATE")
        return state

    def accept(self, deal_id, anchor):
        return self._step("acknowledge_deal",deal_id,anchor)

    def deliver(self, deal_id, anchor, items):
        return self._step("submit_delivery",deal_id,anchor,items)

    def review(self, deal_id, anchor):
        return self._step("submit_verification",deal_id,anchor)

    def withdraw(self, deal_id, anchor):
        return self._step("decline" if self._role=="provider" else "cancel",deal_id,anchor)

    def export(self, deal_id, anchor):
        self._permit("get_verification",deal_id,anchor=anchor)
        package = self._call("get_verification",deal_id=deal_id)
        decision = verify(package,self._policy,anchor)
        need(package["bundle"]["proposal"]["spec"]["dealId"] == deal_id,"BINDING")
        return {"historicalDecision":decision,"package":package}
