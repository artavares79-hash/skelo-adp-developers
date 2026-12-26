"""Canonicalization behavior, incl. P1 from ADP-v0.1-test-vectors.md
and the JCS-number discrepancy discovered while building this
implementation (see CONFORMANCE.md 'bekannte Spec-Unklarheiten')."""
import pytest

from adp.canonical import CanonicalizationError, canonicalize, sha256_hex


def test_p1_key_reordering_is_deterministic():
    a = {"totals": {"A": 120.5, "B": 44.0}}
    b = {"totals": {"B": 44.0, "A": 120.5}}
    assert canonicalize(a) == canonicalize(b)
    assert sha256_hex(canonicalize(a)) == sha256_hex(canonicalize(b))


def test_jcs_integer_valued_float_serializes_without_decimal_point():
    # RFC 8785 §3.2.2.3 mandates ECMAScript Number::toString, under which
    # 44.0 serializes as "44", not "44.0". This is the exact point where
    # ADP-v0.1.md's own T1 worked example / test-vectors document diverge
    # from strict JCS — see CONFORMANCE.md.
    assert canonicalize({"x": 44.0}) == b'{"x":44}'
    assert canonicalize({"x": 44.1}) == b'{"x":44.1}'
    assert canonicalize({"x": 0.0}) == b'{"x":0}'
    assert canonicalize({"x": -0.0}) == b'{"x":0}'


def test_out_of_documented_scope_number_raises():
    with pytest.raises(CanonicalizationError):
        canonicalize({"x": 1e30})


def test_key_sorting_is_unicode_code_point_order():
    obj = {"b": 1, "a": 2, "B": 3, "A": 4}
    assert canonicalize(obj) == b'{"A":4,"B":3,"a":2,"b":1}'


def test_nested_arrays_and_null_and_bool():
    obj = {"arr": [1, "x", None, True, False]}
    assert canonicalize(obj) == b'{"arr":[1,"x",null,true,false]}'
