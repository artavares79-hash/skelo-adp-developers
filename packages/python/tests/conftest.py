import sys
from pathlib import Path


import pytest

from adp.crypto import Keypair


@pytest.fixture
def buyer_keypair() -> Keypair:
    # Deterministic TEST-ONLY seed. Never use in production.
    return Keypair.from_seed("did:key:buyer-a-1", bytes(range(32)))


@pytest.fixture
def verifier_keypair() -> Keypair:
    # Same key material reused as "buyer-verifier-1" role in T1 (buyer is
    # its own verifier there, per AcceptanceSpec.verifierAuthorization).
    return Keypair.from_seed("did:key:buyer-verifier-1", bytes(range(32)))


@pytest.fixture
def other_keypair() -> Keypair:
    # An unrelated key, used for negative "unauthorized verifier" tests.
    seed = bytes([(i * 7 + 3) % 256 for i in range(32)])
    return Keypair.from_seed("did:key:someone-else", seed)


@pytest.fixture(autouse=True)
def _legacy_fixture_dates(request, monkeypatch):
    """The v0.1.2 fixtures use fixed historical validity windows. Production default is the wall-clock policy (hardening F1); the legacy
    suites opt out explicitly. Tests in test_hardening*.py never get this and run under the secure defaults."""
    if "hardening" not in request.module.__name__:
        from adp import settlement
        monkeypatch.setattr(settlement, "DEFAULT_EXPIRY_POLICY", "result-timestamp-only")
    yield
