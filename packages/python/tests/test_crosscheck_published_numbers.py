"""Cross-checks this independent implementation's computed values
against the numbers published in ADP-v0.1.md §13 and
ADP-v0.1-test-vectors.md.

This file exists to make the JCS-float discrepancy (discovered while
building Implementation A, see CONFORMANCE.md) visible and reproducible
rather than silently worked around. It intentionally documents BOTH
which published numbers this implementation CAN reproduce exactly
(everything that does not depend on the delivery payload's floats) and
which ones it CANNOT (anything downstream of the delivery hash), with
the reason spelled out inline.
"""
from adp import models
from adp.canonical import canonicalize, sha256_hex
from adp.crypto import Keypair

PUBLISHED_ACCEPTANCE_SPEC_HASH = "d705d7857c8ab5bfbdeed975e9439e0cde368efcfe8fd6fe798add8c0518efae"
PUBLISHED_DELIVERY_HASH_PASS = "aa9875e08969d338d1d0a0ac7280836facdf95a24d1ef9bdbeff86273e7bdf4e"
PUBLISHED_DELIVERY_HASH_TAMPERED = "5a8e3fc811819c2c0a14cfac0fd583f57c8fc2fd7ff62c925a6dadfc701444d6"
PUBLISHED_VERIFICATION_RESULT_HASH = "4cf39a3ca30513d93793e76e39bbb04a559e86ca8f453f7345ef2fc0910eae50"
PUBLISHED_DEAL_RECORD_CHAIN_HASH = "c36f830f6035edbcddfa7500f3d8dfa176e5e66bdf332f2da3c54e247d49f2b7"

DELIVERY_OK = {"totals": {"A": 120.5, "B": 44.0}}
DELIVERY_TAMPERED = {"totals": {"A": 120.5, "B": 44.1}}


def test_tampered_delivery_hash_matches_published_value():
    # 44.1 is NOT integer-valued, so naive json.dumps and strict RFC 8785
    # JCS number formatting agree here — this value DOES match.
    h = sha256_hex(canonicalize(DELIVERY_TAMPERED))
    assert h == PUBLISHED_DELIVERY_HASH_TAMPERED


def test_ok_delivery_hash_does_NOT_match_published_value_documented_jcs_discrepancy():
    """DISCOVERED SPEC/TEST-VECTOR DISCREPANCY (reported in CONFORMANCE.md
    and in the Phase 2A chat report):

    ADP-v0.1.md §6 normatively requires RFC 8785 JCS. Under strict JCS,
    number formatting follows ECMAScript Number::toString, under which
    the integer-valued float 44.0 serializes as "44" (no decimal point).
    ADP-v0.1.md §13.5/§13.6 and ADP-v0.1-test-vectors.md instead publish
    a hash computed by naively keeping "44.0" (Python's default float
    repr in json.dumps), which is NOT RFC-8785-conformant for this value.

    This test proves the two disagree: computing the delivery hash with
    a strictly correct JCS canonicalizer for {"totals":{"A":120.5,"B":44.0}}
    yields a DIFFERENT hash than the one printed in the spec documents.
    This is expected and is the point of this test — it is not a bug in
    this implementation.
    """
    h = sha256_hex(canonicalize(DELIVERY_OK))
    assert h != PUBLISHED_DELIVERY_HASH_PASS
    assert h == "5770e1a47a18adf70baf4b335998bfc10d4df98927e6878a556ef26825f83d10"


def test_acceptance_spec_hash_cannot_match_published_value_because_it_embeds_the_wrong_expectedHash():
    """Consequence of the above: since ADP-v0.1.md's published AcceptanceSpec
    embeds the (non-JCS-conformant) delivery hash as `expectedHash`, an
    AcceptanceSpec built with the CORRECT expectedHash necessarily differs
    in content from the published example, and therefore also produces a
    different acceptanceSpecHash. This is downstream of the same root
    cause, not a second, independent issue."""
    correct_expected_hash = sha256_hex(canonicalize(DELIVERY_OK))
    kp = Keypair.from_seed("did:key:buyer-a-1", bytes(range(32)))
    spec = models.build_acceptance_spec(
        deal_id="8f14e45f-ceea-467e-9c99-2c8e3b6a1c1f",
        subject_hash=sha256_hex(b"normalize-and-sum-csv-by-category:v1"),
        verification_method={"type": "hash-equals", "algorithm": "sha-256", "canonicalization": "JCS-RFC8785"},
        acceptance_condition={"expectedHash": correct_expected_hash},
        verifier_authorization={"mode": "designated-key", "verifierKeyId": "did:key:buyer-verifier-1",
                                 "verifierPubKey": kp.public_key_b64u},
        not_before="2026-09-22T10:00:00Z", not_after="2026-09-22T10:10:00Z",
        evidence_requirements=["delivery-hash"], issuer="agent:buyer-a.example",
    )
    h = models.acceptance_spec_hash(spec)
    assert h != PUBLISHED_ACCEPTANCE_SPEC_HASH
