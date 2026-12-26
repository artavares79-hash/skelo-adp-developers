"""Payment-free agreement between two AI agents with ADP v0.1.2 - the complete life cycle in one readable script.

    python python/run_demo.py                              # happy path  -> out/happy/
    python python/run_demo.py --scenario reject-wrong-delivery
    python python/run_demo.py --list

Agent A (requester) wants a job done; Agent B (provider) does it. No wallet, no money, no AP2/x402, no network.
The agents only exchange JSON *files* in the output folder (like messages on a wire); they never share objects or private keys.

   1 A  states what it authorises          -> 00_authorization.json   (signed statement; its hash goes into the closing record)
   2 A  freezes the terms BEFORE the work  -> 01_proposal.json        (AcceptanceSpec, signed by A: what counts as success, who may judge, until when)
   3 B  reads the terms and countersigns   -> 02_agreement.json       (providerAck: B's signature over exactly these terms)
   4 A  sends the task input               -> 03_input.json
   5 B  delivers the result                -> 04_delivery.json
   6 A's verifier re-checks, signs verdict -> 05_check_log.json, 06_verification.json   (VerificationResult PASS/FAIL + evidence hashes)
   7 A  applies the release rule           -> 07_decision.json        (accept = ALLOWED, reject = DENIED) - the reference engine decides
   8 A  writes the closing record          -> 08_record.json          (DealRecord: SETTLED = successfully released, REJECTED = not released)
Then anybody can run `python python/verify_independent.py <folder>` (or the Node.js twin) to re-check everything from the files and public keys alone.
"""
import argparse
import datetime
import sys
import uuid
from pathlib import Path

from common import (EXCHANGE_FILES, TASK_INPUT, Keypair, dealrecord, models, object_hash, persistence, read_json, settlement, sign_object, solve, state_machine,
                    verify_object_signature, write_json)

SCENARIOS = {
    "happy": "Everything correct: the result is accepted and a closing record is written.",
    "reject-wrong-delivery": "B delivers a wrong total: the verifier signs FAIL, the result is rejected, a REJECTED record is written.",
    "missing-evidence": "The verifier signs PASS but leaves out the required check-log evidence: release is refused (deal stays open).",
    "forged-countersignature": "Someone other than B signs the countersignature: A refuses to start the deal.",
    "unauthorized-verifier": "A stranger signs the verification result: release is refused.",
    "expired": "The verification arrives after the agreed validity window: release is refused.",
    "replay": "Like happy, then the same result is presented again (and once more with a fresh nonce): both attempts are refused.",
}


def utc(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


class Agent:
    """One participant. Holds its own private key; everything it tells the other side is a JSON file."""

    def __init__(self, name):
        self.name = name
        self.key = Keypair.generate(f"agent:{name}.example")

    @property
    def public(self):
        return {"kid": self.key.kid, "publicKey": self.key.public_key_b64u}


def run(scenario, out_dir, state_db=None):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name in EXCHANGE_FILES + ["09_replay_attempts.json", "public_keys.json", "scenario.json"]:
        (out / name).unlink(missing_ok=True)
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    deal_id = str(uuid.uuid4())
    A, B = Agent("requester"), Agent("provider")
    verifier_key = Keypair.generate("agent:requester-verifier.example") if scenario != "unauthorized-verifier" else None   # A's checking service
    verifier = verifier_key or Keypair.generate("agent:requester-verifier.example")
    stranger = Keypair.generate("agent:stranger.example")
    state = state_machine.Deal(deal_id)
    log = []
    say = lambda text: (log.append(text), print(text))

    # public keys are exchanged out-of-band in real life (identity layer, key directory); here they go into one file
    write_json(out / "public_keys.json", {"requester": A.public, "provider": B.public,
                                          "verifier": {"kid": verifier.kid, "publicKey": verifier.public_key_b64u}})

    # ---- 1. A: authorisation statement ---------------------------------------------------------------------------------------------------------
    statement = {"dealId": deal_id, "grantedBy": A.key.kid, "scope": "normalise-invoice-lines:v1", "note": "Agent A authorises this single job."}
    write_json(out / "00_authorization.json", {"statement": statement, "signature": sign_object(statement, A.key)})
    say(f"[1] A signed an authorisation statement for deal {deal_id}")

    # ---- 2. A: freeze the terms BEFORE any work -------------------------------------------------------------------------------------------------
    expected = solve(TASK_INPUT)
    spec = models.sign_acceptance_spec(models.build_acceptance_spec(
        deal_id=deal_id,
        subject_hash=object_hash({"task": "normalise-invoice-lines:v1", "input": TASK_INPUT}),          # what was agreed, as a hash
        verification_method={"type": "hash-equals", "algorithm": "sha-256", "canonicalization": "JCS-RFC8785"},
        acceptance_condition={"expectedHash": object_hash(expected)},                                     # success = delivered result hashes to this
        verifier_authorization={"mode": "designated-key", "verifierKeyId": verifier.kid, "verifierPubKey": verifier.public_key_b64u},   # who may judge
        not_before=utc(now - datetime.timedelta(minutes=1)), not_after=utc(now + datetime.timedelta(hours=1)),
        evidence_requirements=["delivery-hash", "check-log"],                                             # proofs every verdict MUST carry
        issuer=A.key.kid), A.key)
    write_json(out / "01_proposal.json", spec)
    spec_hash = models.acceptance_spec_hash(spec)
    say(f"[2] A froze the terms (acceptanceSpecHash {spec_hash[:16]}...)")

    # ---- 3. B: review the terms, countersign --------------------------------------------------------------------------------------------------
    proposal = read_json(out / "01_proposal.json")                                                       # B only sees the file
    assert models.verify_acceptance_spec_signature_with_key(proposal, A.public["publicKey"]), "B: A's signature on the terms is invalid"
    agreement = models.sign_provider_ack(proposal, B.key)
    if scenario == "forged-countersignature":
        agreement["providerAck"] = {"kid": B.key.kid, "sig": sign_object({"not": "the terms"}, stranger)["sig"]}
    write_json(out / "02_agreement.json", agreement)
    agreement = read_json(out / "02_agreement.json")                                                      # A only sees the file
    if not models.verify_provider_ack(agreement, B.public["publicKey"]):
        say("[3] A REFUSES: the countersignature does not verify against B's key - the deal is not started")
        write_json(out / "07_decision.json", {"decision": "NOT_STARTED", "reason": "providerAck invalid", "state": state.state.value})
        write_json(out / "scenario.json", {"scenario": scenario, "dealId": deal_id, "log": log})
        return {"scenario": scenario, "decision": "NOT_STARTED", "outcome": None}
    state.transition(state_machine.DealState.ACCEPTANCE_LOCKED)
    say("[3] B countersigned; the terms are locked (ACCEPTANCE_LOCKED)")

    # ---- 4./5. input -> B works -> delivery ------------------------------------------------------------------------------------------------
    write_json(out / "03_input.json", {"dealId": deal_id, "input": TASK_INPUT})
    task = read_json(out / "03_input.json")
    result = solve(task["input"])
    if scenario == "reject-wrong-delivery":
        result = dict(result, totalCents=result["totalCents"] + 1)                                        # B makes a mistake
    write_json(out / "04_delivery.json", {"dealId": deal_id, "result": result})
    delivery = read_json(out / "04_delivery.json")
    delivery_hash = object_hash(delivery["result"])
    state.transition(state_machine.DealState.DELIVERED)
    say(f"[4] A sent the input, [5] B delivered a result (hash {delivery_hash[:16]}...)")

    # ---- 6. A's verifier re-checks and signs the verdict -------------------------------------------------------------------------------------
    equal = delivery_hash == agreement["acceptanceCondition"]["expectedHash"]
    check_log = {"check": "hash-equals", "dealId": deal_id, "deliveryHash": delivery_hash, "expectedHash": agreement["acceptanceCondition"]["expectedHash"], "equal": equal}
    write_json(out / "05_check_log.json", check_log)
    refs = [{"type": "delivery-hash", "hash": delivery_hash}, {"type": "check-log", "hash": object_hash(check_log)}]
    if scenario == "missing-evidence":
        refs = [{"type": "delivery-hash", "hash": delivery_hash}]
    signer = stranger if scenario == "unauthorized-verifier" else verifier
    stamp = utc(now + datetime.timedelta(hours=2)) if scenario == "expired" else utc(now + datetime.timedelta(seconds=5))
    vr = models.sign_verification_result(models.build_verification_result(
        deal_id=deal_id, acceptance_spec_hash=spec_hash, delivery_hash=delivery_hash, verifier_id=signer.kid, result="PASS" if equal else "FAIL",
        evidence_refs=refs, timestamp=stamp, nonce=str(uuid.uuid4())), signer)
    write_json(out / "06_verification.json", vr)
    vr = read_json(out / "06_verification.json")
    say(f"[6] verifier signed {vr['result']} with {len(vr['evidenceRefs'])} evidence reference(s)")

    # ---- 7. A applies the release rule (the reference engine) ---------------------------------------------------------------------------------
    # Replay / one-time-release state: in memory by default; with --state-db it lives in a SQLite file that survives restarts and is safe across processes.
    engine = persistence.PersistentSettlementEngine(state_db) if state_db else settlement.SettlementEngine()
    try:
        decision = engine.evaluate(spec=agreement, issuer_pubkey_b64u=A.public["publicKey"], vr=vr, bound_acceptance_spec_hash=spec_hash,
                                   actual_delivery_hash=delivery_hash, require_provider_ack=B.public["publicKey"])
        verdict, reason = decision.decision.value, decision.reason
    except Exception as exc:                                       # the engine raises a named ADP error for every invalid situation
        verdict, reason = "ERROR", f"{type(exc).__name__}: {exc}"
    say(f"[7] release decision: {verdict} - {reason}")

    # ---- 8. closing record -----------------------------------------------------------------------------------------------------------------------
    outcome = None
    if verdict == "ALLOWED":
        if state_db:
            engine.claim_release(deal_id, spec_hash)                         # atomic claim BEFORE the real release; everybody else gets AlreadySettled
            engine.complete_release(deal_id, spec_hash)                     # ... and confirm after it (a crash in between leaves the deal 'in doubt', never released twice)
        else:
            engine.mark_consumed(deal_id, spec_hash)                         # one-time use: this agreement can never release twice
        state.transition(state_machine.DealState.VERIFIED_PASS)
        state.transition(state_machine.DealState.SETTLED, settlement=decision)     # SETTLED only exists together with the engine's ALLOWED result for this deal
        outcome = "SETTLED"
    elif verdict == "DENIED" and vr["result"] == "FAIL":
        state.transition(state_machine.DealState.VERIFIED_FAIL)
        state.transition(state_machine.DealState.REJECTED)
        outcome = "REJECTED"
    if outcome:
        record = dealrecord.build_deal_record(deal_id=deal_id, outcome=outcome, entries=[
            {"type": "adp.acceptance_spec", "hash": spec_hash},
            {"type": "adp.verification_result", "hash": models.verification_result_hash(vr)},
            {"type": "a2a.artifact", "hash": delivery_hash},                                              # the delivered artifact (prefix required by the spec)
            {"type": "adp.owner_authorization", "hash": object_hash(statement)},                          # payment-free authorisation reference
            {"type": "adp.provider_ack", "hash": object_hash(agreement["providerAck"])}],
            verification_result=vr, verifier_pubkey_b64u=agreement["verifierAuthorization"]["verifierPubKey"])   # a SETTLED record carries the signed PASS as proof
        write_json(out / "08_record.json", record)
        say(f"[8] closing record written: {outcome}, chainHash {record['chainHash'][:16]}...")
    else:
        say("[8] no closing record: the deal stays open (release refused)")
    write_json(out / "07_decision.json", {"decision": verdict, "reason": reason, "state": state.state.value})

    if scenario == "replay" and outcome == "SETTLED":
        attempts = {}
        try:
            engine.evaluate(spec=agreement, issuer_pubkey_b64u=A.public["publicKey"], vr=vr, bound_acceptance_spec_hash=spec_hash, actual_delivery_hash=delivery_hash,
                            require_provider_ack=B.public["publicKey"])
            attempts["same_result_again"] = "ALLOWED (WRONG)"
        except Exception as exc:
            attempts["same_result_again"] = type(exc).__name__
        fresh = models.sign_verification_result(models.build_verification_result(
            deal_id=deal_id, acceptance_spec_hash=spec_hash, delivery_hash=delivery_hash, verifier_id=verifier.kid, result="PASS", evidence_refs=refs,
            timestamp=utc(now + datetime.timedelta(seconds=9)), nonce=str(uuid.uuid4())), verifier)
        try:
            engine.evaluate(spec=agreement, issuer_pubkey_b64u=A.public["publicKey"], vr=fresh, bound_acceptance_spec_hash=spec_hash, actual_delivery_hash=delivery_hash,
                            require_provider_ack=B.public["publicKey"])
            attempts["fresh_nonce_after_release"] = "ALLOWED (WRONG)"
        except Exception as exc:
            attempts["fresh_nonce_after_release"] = type(exc).__name__
        write_json(out / "09_replay_attempts.json", attempts)
        say(f"[9] replay attempts refused: {attempts}")
    write_json(out / "scenario.json", {"scenario": scenario, "dealId": deal_id, "log": log})
    return {"scenario": scenario, "decision": verdict, "outcome": outcome}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scenario", default="happy", choices=sorted(SCENARIOS))
    ap.add_argument("--out")
    ap.add_argument("--state-db", help="keep replay/one-time-release state in this SQLite file (durable, multi-process safe)")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    if args.list:
        for name, text in SCENARIOS.items():
            print(f"{name:26s} {text}")
        return 0
    out = args.out or str(Path(__file__).resolve().parents[1] / "out" / args.scenario)
    summary = run(args.scenario, out, state_db=args.state_db)
    print(f"\nExchange files are in {out}\nNext: python python/verify_independent.py \"{out}\"")
    return 0


if __name__ == "__main__":
    sys.exit(main())
