"""Helper process for test_persistence.py - NOT a test. Each invocation is a separate OS process that waits for a barrier file (so that all workers hit
the database at the same instant) and then performs one operation, printing a JSON result."""
import json
import os
import sys
import time
from pathlib import Path

from adp import models                                   # noqa: E402
from adp.canonical import canonicalize, sha256_hex       # noqa: E402
from adp.crypto import Keypair                           # noqa: E402
from adp.errors import AlreadySettled                    # noqa: E402
from adp.persistence import DurableState, PersistentSettlementEngine  # noqa: E402

mode, db, barrier = sys.argv[1], sys.argv[2], sys.argv[3]
args = sys.argv[4:]
PREPARED = DurableState(db) if mode in ("nonce", "claim", "many") else None      # open the database BEFORE the barrier so the race is on the operation itself
if barrier != "-":
    Path(barrier + f".ready.{os.getpid()}").write_text("ready")        # tell the test this process is fully prepared and waiting
while barrier != "-" and not os.path.exists(barrier):
    time.sleep(0.001)

DEAL, SPEC = "3c1f6a52-7d0e-4b8a-9a52-6f2f0b1d7e33", "ab" * 32


def fixture(nonce):
    issuer, verifier = Keypair.from_seed("agent:issuer", bytes([1]) * 32), Keypair.from_seed("did:key:verifier", bytes([2]) * 32)
    provider = Keypair.from_seed("agent:provider", bytes([3]) * 32)
    report = {"claims": 3}
    delivery_hash = sha256_hex(canonicalize(report))
    spec = models.sign_acceptance_spec(models.build_acceptance_spec(
        deal_id=DEAL, subject_hash=sha256_hex(b"s"), verification_method={"type": "hash-equals", "algorithm": "sha-256", "canonicalization": "JCS-RFC8785"},
        acceptance_condition={"expectedHash": delivery_hash}, verifier_authorization={"mode": "designated-key", "verifierKeyId": verifier.kid, "verifierPubKey": verifier.public_key_b64u},
        not_before="2026-10-29T09:00:00Z", not_after="2026-10-29T10:00:00Z", evidence_requirements=["delivery-hash"], issuer=issuer.kid), issuer)
    spec = models.sign_provider_ack(spec, provider)
    vr = models.sign_verification_result(models.build_verification_result(
        deal_id=DEAL, acceptance_spec_hash=models.acceptance_spec_hash(spec), delivery_hash=delivery_hash, verifier_id=verifier.kid, result="PASS",
        evidence_refs=[{"type": "delivery-hash", "hash": delivery_hash}], timestamp="2026-10-29T09:30:00Z", nonce=nonce), verifier)
    return spec, vr, issuer.public_key_b64u, provider.public_key_b64u, delivery_hash


if mode == "nonce":
    print(json.dumps(PREPARED.register_nonce(DEAL, "verifier-1", "n-1")))
elif mode == "claim":
    print(json.dumps(PREPARED.claim_release(DEAL, SPEC, claimant=f"worker-{os.getpid()}")))
elif mode == "many":
    worker, count = int(args[0]), int(args[1])
    state, won = PREPARED, []
    for i in range(count):
        state.register_nonce(f"deal-{i}", "v", f"n-w{worker}")
        if state.claim_release(f"deal-{i}", SPEC):
            won.append(i)
    print(json.dumps(won))
elif mode == "claim_then_crash":
    DurableState(db).claim_release(DEAL, SPEC, claimant="crashing-worker")
    os._exit(137)                                          # hard crash: no cleanup, no commit hooks, no atexit
elif mode == "nonce_then_crash":
    DurableState(db).register_nonce(DEAL, "verifier-1", "n-crash")
    os._exit(137)
elif mode == "release":
    spec, vr, issuer_pub, provider_pub, delivery_hash = fixture(nonce=f"nonce-{args[0]}")
    engine = PersistentSettlementEngine(db, expiry_policy="result-timestamp-only")  # fixed historical fixture dates
    try:
        decision = engine.evaluate(spec=spec, issuer_pubkey_b64u=issuer_pub, vr=vr, bound_acceptance_spec_hash=models.acceptance_spec_hash(spec),
                                   actual_delivery_hash=delivery_hash, require_provider_ack=provider_pub)
        if decision.decision.value != "ALLOWED":
            print(json.dumps({"worker": args[0], "result": "DENIED"}))
        else:
            engine.claim_release(DEAL, models.acceptance_spec_hash(spec))       # exactly one worker gets past this line
            time.sleep(0.05)                                                    # the 'real release' (side effect) would happen here
            engine.complete_release(DEAL, models.acceptance_spec_hash(spec))
            print(json.dumps({"worker": args[0], "result": "RELEASED"}))
    except AlreadySettled:
        print(json.dumps({"worker": args[0], "result": "ALREADY_SETTLED"}))
    except ValueError as exc:
        print(json.dumps({"worker": args[0], "result": "REPLAY" if "replay" in str(exc) else f"ValueError {exc}"}))
else:
    sys.exit("unknown mode")
