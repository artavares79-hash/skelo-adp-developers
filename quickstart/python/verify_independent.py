"""Independent verification of an ADP exchange folder - uses ONLY the files in the folder (plus the vendored reference library). It never sees any
private key and never talks to any of the parties.

    python python/verify_independent.py out/happy            # human readable
    python python/verify_independent.py out/happy --json     # machine readable (the Node.js twin prints the same structure)

In real life the public keys (public_keys.json) come from YOUR OWN trusted source (key directory, earlier contact, signed agent card); a verifier who
takes the keys from the same bundle only proves internal consistency, not who the parties are. ADP deliberately leaves identity outside the protocol.
Exit code 0 = every check passed (VALID_ACCEPTED or VALID_REJECTED), 1 = at least one check failed (INVALID).
"""
import datetime
import json
import sys
from pathlib import Path

from common import dealrecord, models, object_hash, read_json, settlement, verify_object_signature

CHECKS = ["spec_hash_matches_record", "issuer_signature_valid", "provider_countersignature_valid", "verifier_authorized_and_signature_valid",
          "vr_binds_spec_and_delivery", "verifier_verdict_correct", "evidence_requirements_met", "check_log_hash_matches", "within_validity_window",
          "release_decision_consistent", "record_chain_hash_matches", "record_complete_and_payment_free", "authorization_signed_by_issuer", "ack_bound_in_record"]


def when(rfc3339):
    """Compare instants, not strings (offsets such as +01:00 are legal RFC 3339)."""
    return datetime.datetime.fromisoformat(rfc3339.replace("Z", "+00:00"))


def verify(folder):
    folder = Path(folder)
    results = {name: (False, "not evaluated") for name in CHECKS}

    def load(name):
        try:
            return read_json(folder / name)
        except (OSError, ValueError):
            return None

    keys, spec, delivery, log, vr = load("public_keys.json"), load("02_agreement.json"), load("04_delivery.json"), load("05_check_log.json"), load("06_verification.json")
    record, auth = load("08_record.json"), load("00_authorization.json")
    if not all([keys, spec, delivery, vr]):
        return finish(results, None, "essential files missing or unreadable")

    def check(name, fn):
        try:
            ok, detail = fn()
        except Exception as exc:                                    # a malformed artifact is a failed check, never a crash
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        results[name] = (bool(ok), detail if detail else ("ok" if ok else "failed"))

    spec_hash = models.acceptance_spec_hash(spec)
    entries = {e["type"]: e["hash"] for e in (record or {}).get("entries", [])}
    result_hash = object_hash(delivery["result"])
    check("spec_hash_matches_record", lambda: (record is not None and spec_hash == entries.get("adp.acceptance_spec") == vr["acceptanceSpecHash"], f"spec {spec_hash[:12]}"))
    check("issuer_signature_valid", lambda: (models.verify_acceptance_spec_signature_with_key(spec, keys["requester"]["publicKey"]) and spec["signature"]["kid"] == keys["requester"]["kid"], ""))
    check("provider_countersignature_valid", lambda: (models.verify_provider_ack(spec, keys["provider"]["publicKey"]) and spec["providerAck"]["kid"] == keys["provider"]["kid"], ""))
    auth_spec = spec["verifierAuthorization"]
    check("verifier_authorized_and_signature_valid", lambda: (vr["verifierId"] == auth_spec["verifierKeyId"] == keys["verifier"]["kid"]
          and verify_object_signature({k: v for k, v in vr.items() if k != "signature"}, vr["signature"], auth_spec["verifierPubKey"]), ""))
    check("vr_binds_spec_and_delivery", lambda: (vr["dealId"] == spec["dealId"] == delivery["dealId"] and vr["acceptanceSpecHash"] == spec_hash and vr["deliveryHash"] == result_hash, ""))
    expected_hash = spec["acceptanceCondition"]["expectedHash"]
    check("verifier_verdict_correct", lambda: ((vr["result"] == "PASS") == (result_hash == expected_hash), f"result {vr['result']}, hashes {'equal' if result_hash == expected_hash else 'differ'}"))
    check("evidence_requirements_met", lambda: (models.check_evidence_requirements(spec, vr) is None, models.check_evidence_requirements(spec, vr) or ""))
    ref = next((r for r in vr.get("evidenceRefs", []) if r.get("type") == "check-log"), None)
    check("check_log_hash_matches", lambda: (ref is not None and log is not None and object_hash(log) == ref["hash"] and log["deliveryHash"] == vr["deliveryHash"], "no check-log evidence" if ref is None else ""))
    check("within_validity_window", lambda: (when(spec["validity"]["notBefore"]) <= when(vr["timestamp"]) <= when(spec["validity"]["notAfter"]), f"{vr['timestamp']} in [{spec['validity']['notBefore']}, {spec['validity']['notAfter']}]"))

    def release():
        decision = settlement.SettlementEngine(expiry_policy="result-timestamp-only").evaluate(   # audit of a CLOSED deal: judged as of the verifier's signed timestamp, not against today's clock
            spec=spec, issuer_pubkey_b64u=keys["requester"]["publicKey"], vr=vr, bound_acceptance_spec_hash=entries["adp.acceptance_spec"],
                                                         actual_delivery_hash=result_hash, require_provider_ack=keys["provider"]["publicKey"])
        consistent = (decision.decision.value == "ALLOWED" and record["outcome"] == "SETTLED") or (decision.decision.value == "DENIED" and record["outcome"] == "REJECTED")
        return consistent, f"engine says {decision.decision.value}, record says {record['outcome']}"
    check("release_decision_consistent", release)
    check("record_chain_hash_matches", lambda: (dealrecord.chain_hash(record["entries"]) == record["chainHash"], ""))
    check("record_complete_and_payment_free", lambda: (dealrecord.build_deal_record(deal_id=record["dealId"], entries=record["entries"], outcome=record["outcome"], verification_result=vr, verifier_pubkey_b64u=spec["verifierAuthorization"]["verifierPubKey"]) == record
          and "adp.owner_authorization" in entries and not any(t.startswith(("ap2.", "x402.", "erc8183.")) for t in entries), ""))
    check("authorization_signed_by_issuer", lambda: (object_hash(auth["statement"]) == entries.get("adp.owner_authorization") and auth["statement"]["dealId"] == spec["dealId"]
          and verify_object_signature(auth["statement"], auth["signature"], keys["requester"]["publicKey"]), ""))
    check("ack_bound_in_record", lambda: (object_hash(spec["providerAck"]) == entries.get("adp.provider_ack"), ""))
    return finish(results, record, "")


def finish(results, record, note):
    failed = [name for name in CHECKS if not results[name][0]]
    if not failed and record:
        verdict = "VALID_ACCEPTED" if record["outcome"] == "SETTLED" else "VALID_REJECTED"
    else:
        verdict = "INVALID"
    return {"verdict": verdict, "outcome": (record or {}).get("outcome"), "failed": failed, "note": note,
            "checks": [{"name": name, "ok": results[name][0], "detail": results[name][1]} for name in CHECKS]}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit(__doc__)
    report = verify(args[0])
    if "--json" in sys.argv:
        print(json.dumps(report, indent=2))
    else:
        for c in report["checks"]:
            print(("PASS  " if c["ok"] else "FAIL  ") + c["name"] + (f"   [{c['detail']}]" if c["detail"] and c["detail"] != "ok" else ""))
        print(f"\nVERDICT: {report['verdict']}" + (f"  (closing record: {report['outcome']})" if report["outcome"] else "") + (f"  failed: {', '.join(report['failed'])}" if report["failed"] else ""))
    return 0 if report["verdict"] != "INVALID" else 1


if __name__ == "__main__":
    sys.exit(main())
