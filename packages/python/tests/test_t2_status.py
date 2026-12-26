"""T2 (verdeckte Testsuite) — implemented only as far as ADP-v0.1.md §14
is unambiguous.

ADP-v0.1.md §14.1/§14.2/§14.3 fully and unambiguously define the
ADP-level objects and checks for T2: the `sandboxed-test-suite`
verificationMethod, testSuiteHash pre-binding, the verifier's
self-check of its own local suite against that hash, and the
`test-execution-log-hash` evidence requirement. This test exercises
exactly that ADP-level protocol machinery.

Deliberately NOT implemented (documented, not silently invented): an
actual sandboxed code-execution engine. Running untrusted delivered
code in a real sandbox is tooling the VERIFIER operates — the spec
only defines the `sandboxProfile` *fields* a verifier must honor
(§3.3), not the sandbox technology itself, and it is not part of "ADP
Core v0.1" as scoped by the Phase-2A task ("nur ADP Core", no sandbox
runtime listed). This test therefore SIMULATES the verifier's suite
execution with a trivial Python function standing in for a real
sandbox, clearly marked as such. This is not a spec ambiguity; it is
a deliberate implementation-scope boundary.
"""
from __future__ import annotations

from adp import models, settlement
from adp.canonical import canonicalize, sha256_hex

DEAL_ID_T2 = "1b2c3d4e-0000-4000-8000-000000000002"

# The "test suite" — never sent to the provider. Only its hash is bound
# into the AcceptanceSpec before execution (§14.1).
_TEST_SUITE_SOURCE = b"def test_add():\n    assert add(2, 3) == 5\n"
_TEST_SUITE_HASH = sha256_hex(_TEST_SUITE_SOURCE)


def _simulated_sandbox_run(delivered_source: str) -> int:
    """NOT a real sandbox. Stands in for whatever out-of-ADP tooling a
    verifier uses to satisfy AcceptanceSpec.verificationMethod.sandboxProfile
    (§3.3) and produce an exit code. Executes the delivered `add`
    function against the (locally-held, never-disclosed) test suite by
    literally running the assertion in-process — acceptable ONLY because
    this is a conformance-test fixture, never a security boundary."""
    ns: dict = {}
    exec(delivered_source, ns)  # noqa: S102 - deliberate, isolated test fixture only
    try:
        assert ns["add"](2, 3) == 5
        return 0
    except Exception:
        return 1


def test_t2_acceptance_spec_binds_test_suite_hash_before_execution(buyer_keypair, verifier_keypair):
    unsigned_spec = models.build_acceptance_spec(
        deal_id=DEAL_ID_T2,
        subject_hash=sha256_hex(b"implement pure function add(a, b) -> a + b : v1"),
        verification_method={
            "type": "sandboxed-test-suite",
            "testSuiteHash": _TEST_SUITE_HASH,
            "sandboxProfile": {"maxRuntimeSeconds": 30, "maxMemoryMB": 512, "network": "none"},
        },
        acceptance_condition={"requiredExitCode": 0},
        verifier_authorization={"mode": "designated-key", "verifierKeyId": "did:key:buyer-verifier-1",
                                 "verifierPubKey": verifier_keypair.public_key_b64u},
        not_before="2026-09-22T10:00:00Z", not_after="2026-09-22T10:10:00Z",
        evidence_requirements=["delivery-hash", "test-execution-log-hash"],
        issuer="agent:buyer-a.example",
    )
    spec = models.sign_acceptance_spec(unsigned_spec, buyer_keypair)

    # Provider only ever sees testSuiteHash, never the plaintext suite source.
    provider_visible_spec = dict(spec)
    assert _TEST_SUITE_SOURCE.decode() not in str(provider_visible_spec)
    assert provider_visible_spec["verificationMethod"]["testSuiteHash"] == _TEST_SUITE_HASH

    # Provider delivers correct code.
    delivered_source = "def add(a, b):\n    return a + b\n"
    delivery_hash = sha256_hex(canonicalize({"source": delivered_source}))

    # Verifier self-check (§14.2 step 2): its OWN local suite hash must
    # match what the spec bound before it trusts using it.
    assert sha256_hex(_TEST_SUITE_SOURCE) == spec["verificationMethod"]["testSuiteHash"]

    exit_code = _simulated_sandbox_run(delivered_source)
    execution_log = f"stdout=;stderr=;exitCode={exit_code};runtimeMs=1"
    log_hash = sha256_hex(execution_log.encode("utf-8"))

    result_value = "PASS" if exit_code == spec["acceptanceCondition"]["requiredExitCode"] else "FAIL"
    unsigned_vr = models.build_verification_result(
        deal_id=DEAL_ID_T2,
        acceptance_spec_hash=models.acceptance_spec_hash(spec),
        delivery_hash=delivery_hash,
        verifier_id="did:key:buyer-verifier-1",
        result=result_value,
        evidence_refs=[
            {"type": "delivery-hash", "hash": delivery_hash},
            {"type": "test-execution-log-hash", "hash": log_hash},
        ],
        timestamp="2026-09-22T10:04:12Z",
        nonce="nonce-t2-1",
    )
    vr = models.sign_verification_result(unsigned_vr, verifier_keypair)

    engine = settlement.SettlementEngine()
    result = engine.evaluate(
        spec=spec, issuer_pubkey_b64u=buyer_keypair.public_key_b64u, vr=vr,
        bound_acceptance_spec_hash=models.acceptance_spec_hash(spec),
        actual_delivery_hash=delivery_hash,
    )
    assert result_value == "PASS"
    assert result.decision == settlement.SettlementDecision.ALLOWED
