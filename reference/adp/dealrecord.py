"""Deterministic record builder for ADP v0.1.2."""
from __future__ import annotations

import hashlib

from .canonical import CanonicalizationError

RECORD_VERSION = "adp-record/0.1"

# ADP-v0.1.1.md, "DealRecord" section, "Pflicht- vs. optionale Einträge":
# these four entry-type PREFIXES must each be represented at least once.
REQUIRED_ENTRY_TYPE_PREFIXES = ("adp.acceptance_spec", "adp.verification_result", "ap2.", "a2a.artifact")   # v0.1.1 (kept for importers)

# v0.1.2 (P2): the owner-authorization entry is satisfied by an AP2 mandate reference OR by the payment-neutral `adp.owner_authorization`
# (the spec has always said "ap2.* or equivalent"). Each group needs at least one matching entry type. Nothing else changes: same
# chainHash algorithm, same outcomes, existing records stay valid.
REQUIRED_ENTRY_GROUPS = (("adp.acceptance_spec",), ("adp.verification_result",), ("ap2.", "adp.owner_authorization"), ("a2a.artifact",))


class DealRecordError(Exception):
    pass


class DuplicateEntryType(DealRecordError):
    """ADP-v0.1.1.md §13.10 point 1a: entries[] MUST NOT contain two
    entries with the same `type`."""


def _check_no_duplicate_types(entries: list[dict]) -> None:
    seen: set[str] = set()
    for e in entries:
        t = e["type"]
        if t in seen:
            raise DuplicateEntryType(
                f"DealRecord.entries contains more than one entry of type {t!r} — "
                "ADP-v0.1.1.md §13.10 requires at most one entry per type"
            )
        seen.add(t)


def chain_hash(entries: list[dict]) -> str:
    """ADP-v0.1.1.md §13.10 point 1-2:
      1. entries[] MUST contain at most one entry per `type` (§13.10 point 1a)
      1b. sort entries ascending by 'type' (Unicode code point order) — with
          point 1a held, this is already a total order, no tie-breaker needed
      2. acc0 = SHA-256(b""); acc_i = SHA-256(acc_{i-1} || bytes.fromhex(hash_i))
      3. chainHash = acc_n (hex)
    """
    if not entries:
        raise DealRecordError("DealRecord.entries MUST NOT be empty")
    for e in entries:
        if "type" not in e or "hash" not in e:
            raise DealRecordError(f"entry missing 'type' or 'hash': {e!r}")
    _check_no_duplicate_types(entries)
    ordered = sorted(entries, key=lambda e: e["type"])
    acc = hashlib.sha256(b"").digest()
    for e in ordered:
        try:
            h = bytes.fromhex(e["hash"])
        except ValueError as exc:
            raise CanonicalizationError(f"entry hash is not valid hex: {e['hash']!r}") from exc
        acc = hashlib.sha256(acc + h).digest()
    return acc.hex()


def build_deal_record(*, deal_id: str, entries: list[dict], outcome: str) -> dict:
    if outcome not in ("SETTLED", "REJECTED"):
        raise DealRecordError(f"unsupported outcome: {outcome!r}")
    _check_no_duplicate_types(entries)
    present_types = {e["type"] for e in entries}
    missing = [" or ".join(g) for g in REQUIRED_ENTRY_GROUPS if not any(t.startswith(p) for t in present_types for p in g)]
    if missing:
        raise DealRecordError(f"DealRecord missing required entry type(s) matching: {missing}")
    ordered = sorted(entries, key=lambda e: e["type"])
    return {
        "recordVersion": RECORD_VERSION,
        "dealId": deal_id,
        "entries": ordered,
        "chainHash": chain_hash(entries),
        "outcome": outcome,
    }
