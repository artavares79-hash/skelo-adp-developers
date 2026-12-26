"""ADP (Agent Deal Protocol) reference implementation, version 0.1.2.

Modules:
    adp.canonical     RFC 8785 (JCS) canonical JSON and SHA-256 hashing
    adp.crypto        Ed25519 keys and signatures
    adp.models        AcceptanceSpec / VerificationResult: build, hash, sign, verify; providerAck; evidence rules
    adp.settlement    the release rule (ADP "settlement rule", spec section 5) - in-memory SettlementEngine
    adp.dealrecord    DealRecord and chainHash
    adp.state_machine the minimal deal state machine
    adp.errors        the nine ADP error codes
    adp.persistence   OPTIONAL durable, multi-process-safe replay/consumption state (SQLite, standard library)

Scope: ADP Core only (dealId convention, AcceptanceSpec, VerificationResult, canonicalization, hashing, signing, release rule, replay / double-release
protection, DealRecord, state machine, error model). No transport, no discovery, no identity system, no wallet, no payment rail, no UI.
The normative text is ADP-v0.1.2-EN.md; this package is its executable companion.
"""
__version__ = "0.1.2"
__all__ = ["canonical", "crypto", "models", "settlement", "dealrecord", "state_machine", "errors", "persistence"]
