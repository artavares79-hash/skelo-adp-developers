"""ADP payment-free: deterministic, offline-verifiable pilot profile."""

import json, re, time, uuid
from datetime import datetime, timezone
from pathlib import Path
from .core import models as m
from .core.canonical import object_hash as digest
from .core.crypto import sign_object, verify_object_signature, b64u_encode, b64u_decode
from .core.dealrecord import build_deal_record
from .core.settlement import SettlementEngine

PROFILE = "urn:skelo:adp:ordered-items:1"
ROLES = ("requester", "provider", "verifier", "recorder")


class Refusal(Exception):
    pass


def need(ok, reason="INVALID_INPUT"):
    if not ok:
        raise Refusal(reason)


def exact(x, fields):
    need(type(x) is dict and set(x) == set(fields.split()))


def loads(raw):
    def pairs(xs):
        result = dict(xs)
        need(len(result) == len(xs))
        return result

    def invalid(_):
        raise Refusal("INVALID_INPUT")

    return json.loads(
        raw, object_pairs_hook=pairs, parse_constant=invalid, parse_float=invalid
    )


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now():
    return int(time.time())


def items(xs):
    need(type(xs) is list and 1 <= len(xs) <= 64)
    need(
        all(
            type(x) is str and 0 < len(x) <= 100 and x.strip() == x and x.isprintable()
            for x in xs
        )
    )


def check_policy(p):
    exact(p, "profile tenant keys organizations purpose effect expires limit version")
    need(
        p["profile"] == PROFILE
        and p["purpose"] == "authorized-test"
        and p["effect"] == "local-archive",
        "MANDATE",
    )
    need(
        all(
            type(p[k]) is int and 0 < p[k] < 2**53
            for k in ("limit", "expires", "version")
        )
    )
    need(type(p["tenant"]) is str and p["tenant"].strip())
    for name in ("keys", "organizations"):
        values = p[name]
        exact(values, " ".join(ROLES))
        need(all(type(v) is str and v.strip() == v and v for v in values.values()))
        need(len({v.casefold() for v in values.values()}) == 4, "ROLE_CONFLICT")
    for v in p["keys"].values():
        need(len(b64u_decode(v)) == 32 and b64u_encode(b64u_decode(v)) == v)


def check_task(task):
    exact(task, "operation input dataClass")
    need(
        task["operation"] in ("sort", "sort-unique")
        and task["dataClass"] == "synthetic",
        "OUT_OF_SCOPE",
    )
    items(task["input"])


def unsigned(p, task, i, start, end):
    check_policy(p)
    check_task(task)
    need(str(uuid.UUID(i)) == i and uuid.UUID(i).version == 4)
    need(
        type(start) is int
        and type(end) is int
        and 0 < end - start <= 1800
        and end <= p["expires"],
        "EXPIRED",
    )
    return m.build_acceptance_spec(
        deal_id=i,
        subject_hash=digest(task),
        verification_method={"type": "sandboxed-test-suite", "version": PROFILE},
        acceptance_condition={
            "policyHash": digest(p),
            "required": "exact-ordered-items",
            "order": "unicode-codepoint",
        },
        verifier_authorization={
            "mode": "designated-key",
            "verifierKeyId": "verifier",
            "verifierPubKey": p["keys"]["verifier"],
        },
        not_before=iso(start),
        not_after=iso(end),
        evidence_requirements=["delivery-hash", "test-execution-log-hash"],
        issuer="requester",
    )


def propose(p, task, key, start=None):
    start = now() if start is None else start
    end = min(p["expires"], start + 900)
    spec = unsigned(p, task, str(uuid.uuid4()), start, end)
    return dict(task=task, start=start, end=end, spec=m.sign_acceptance_spec(spec, key))


def signature(body, sig, role, p):
    exact(sig, "alg kid sig")
    need(
        sig["kid"] == role
        and type(sig["sig"]) is str
        and len(sig["sig"]) == 86
        and b64u_encode(b64u_decode(sig["sig"])) == sig["sig"]
        and verify_object_signature(body, sig, p["keys"][role]),
        "SIGNATURE_INVALID",
    )


def check_proposal(q, p):
    exact(q, "task start end spec")
    s = q["spec"]
    base = unsigned(p, q["task"], s["dealId"], q["start"], q["end"])
    need({k: v for k, v in s.items() if k != "signature"} == base, "SPEC_MISMATCH")
    signature(base, s["signature"], "requester", p)
    return m.acceptance_spec_hash(s)


def sign_provider_ack(spec, key):
    body = {k: v for k, v in spec.items() if k not in ("signature", "providerAck")}
    signed = sign_object(body, key)
    return {"kid": signed["kid"], "sig": signed["sig"]}


def delivery_body(h, output):
    items(output)
    return {"profile": PROFILE, "acceptanceSpecHash": h, "items": output}


def delivery(h, output, key):
    body = delivery_body(h, output)
    return {"body": body, "signature": sign_object(body, key)}


def check_delivery(b, p, h):
    q = b["proposal"]
    ack = b["ack"]
    exact(ack, "kid sig")
    signature(
        {k: v for k, v in q["spec"].items() if k != "signature"},
        {"alg": "EdDSA", **ack},
        "provider",
        p,
    )
    d = b["delivery"]
    exact(d, "body signature")
    body = delivery_body(h, d["body"]["items"])
    need(d["body"] == body, "DELIVERY_MISMATCH")
    signature(body, d["signature"], "provider", p)
    return digest(body)


def evaluate_task(task, output):
    xs = task["input"]
    expected = sorted(set(xs) if task["operation"] == "sort-unique" else xs)
    return {
        "suite": PROFILE,
        "subject": digest(task),
        "expected": digest(expected),
        "observed": digest(output),
        "result": "PASS" if expected == output else "FAIL",
    }


def review(b, p, key):
    h = check_proposal(b["proposal"], p)
    dh = check_delivery(b, p, h)
    log = evaluate_task(b["proposal"]["task"], b["delivery"]["body"]["items"])
    vr = m.build_verification_result(
        deal_id=b["proposal"]["spec"]["dealId"],
        acceptance_spec_hash=h,
        delivery_hash=dh,
        verifier_id="verifier",
        result=log["result"],
        evidence_refs=refs(log, dh),
        timestamp=iso(now()),
        nonce=str(uuid.uuid4()),
    )
    return {"log": log, "vr": m.sign_verification_result(vr, key)}


def refs(log, dh):
    return [
        {"type": "delivery-hash", "hash": dh},
        {"type": "test-execution-log-hash", "hash": digest(log)},
    ]


def decision(b, p, anchor, at):
    q = b["proposal"]
    h = check_proposal(q, p)
    need(h == anchor, "SPEC_MISMATCH")
    dh = check_delivery(b, p, h)
    r = b["review"]
    exact(r, "log vr")
    vr = r["vr"]
    exact(
        vr,
        "resultVersion dealId acceptanceSpecHash deliveryHash verifierId result evidenceRefs timestamp nonce signature",
    )
    need(vr["verifierId"] == "verifier", "UNAUTHORIZED_VERIFIER")
    signature(
        {k: v for k, v in vr.items() if k != "signature"},
        vr["signature"],
        "verifier",
        p,
    )
    need(str(uuid.UUID(vr["nonce"])) == vr["nonce"])
    need(
        vr["dealId"] == q["spec"]["dealId"] and vr["acceptanceSpecHash"] == h,
        "SPEC_MISMATCH",
    )
    need(vr["deliveryHash"] == dh, "DELIVERY_MISMATCH")
    log = evaluate_task(q["task"], b["delivery"]["body"]["items"])
    need(
        log == r["log"]
        and vr["result"] == log["result"]
        and vr["evidenceRefs"] == refs(log, dh),
        "EVIDENCE_MISMATCH",
    )
    need(
        type(at) is int
        and q["start"] <= at < q["end"]
        and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", vr["timestamp"])
        and iso(q["start"]) <= vr["timestamp"] <= iso(at),
        "EXPIRED",
    )
    spec = {**q["spec"], "providerAck": b["ack"]}
    res = SettlementEngine().evaluate(
        spec=spec,
        issuer_pubkey_b64u=p["keys"]["requester"],
        vr=vr,
        bound_acceptance_spec_hash=anchor,
        actual_delivery_hash=dh,
        # check_delivery already requires and verifies the provider signature.
    )
    allowed = res.decision.value == "ALLOWED"
    need(allowed == (log["result"] == "PASS"), "INCONSISTENT")
    entries = {
        "adp.acceptance_spec": h,
        "adp.provider_ack": digest(b["ack"]),
        "adp.owner_authorization": digest(p),
        "a2a.artifact": dh,
        "adp.verification_result": m.verification_result_hash(vr),
    }
    record = build_deal_record(
        deal_id=spec["dealId"],
        entries=[dict(type=k, hash=v) for k, v in entries.items()],
        outcome="SETTLED" if allowed else "REJECTED",
    )
    return dict(
        at=at,
        profile=PROFILE,
        action="local-archive" if allowed else "none",
        decision="ALLOWED" if allowed else "DENIED",
        record=record,
        bundleHash=digest(b),
    )


def verify(package, p, anchor):
    exact(package, "bundle receipt signature")
    b = package["bundle"]
    exact(b, "proposal ack delivery review")
    receipt = decision(b, p, anchor, package["receipt"]["at"])
    need(receipt == package["receipt"], "RECEIPT_MISMATCH")
    signature(receipt, package["signature"], "recorder", p)
    return receipt["decision"]


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("package", type=Path)
    parser.add_argument("trusted_policy", type=Path)
    parser.add_argument("saved_spec_hash")
    args = parser.parse_args()
    try:
        result = verify(
            loads(args.package.read_bytes()),
            loads(args.trusted_policy.read_bytes()),
            args.saved_spec_hash,
        )
    except Exception:
        raise SystemExit("NOT_VERIFIABLE")
    print("INTEGRITY_OK", result, "HISTORICAL_ONLY")
