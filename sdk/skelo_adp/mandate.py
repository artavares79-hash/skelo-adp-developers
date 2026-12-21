"""Host-side opt-in for one pre-approved task. Never load from remote agent input."""
from dataclasses import dataclass
from .profile import digest, now


@dataclass(frozen=True)
class Mandate:
    role: str
    policy_hash: str
    expires: int
    actions: frozenset[str]
    deal_id: str
    anchor: str
    task_hash: str

    def __call__(self, request):
        if not (self.deal_id and self.anchor and self.task_hash and
                now() < self.expires and request["policyHash"] == self.policy_hash and
                request["role"] == self.role and request["action"] in self.actions and
                request["deal_id"] == self.deal_id and request["anchor"] == self.anchor):
            return False
        task = request["task"]
        if task is None:
            return request["action"] in {"read_deal", "get_verification"}
        if digest(task) != self.task_hash:
            return False
        if request["action"] == "submit_delivery":
            xs = task["input"]
            return request["output"] == sorted(set(xs) if task["operation"] == "sort-unique" else xs)
        return True
