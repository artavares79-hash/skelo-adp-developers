/** ADP Core v0.1.1 object schemas — §3.2 / §4.2. No fields added beyond the spec. */

export interface Signature {
  alg: "EdDSA";
  kid: string;
  sig: string;
}

export interface HashEqualsVerificationMethod {
  type: "hash-equals";
  algorithm: "sha-256";
  canonicalization: "JCS-RFC8785";
}

export interface SandboxedTestSuiteVerificationMethod {
  type: "sandboxed-test-suite";
  testSuiteHash: string;
  sandboxProfile: {
    maxRuntimeSeconds: number;
    maxMemoryMB: number;
    network: "none" | string;
  };
}

export type VerificationMethod =
  | HashEqualsVerificationMethod
  | SandboxedTestSuiteVerificationMethod;

export interface HashEqualsAcceptanceCondition {
  expectedHash: string;
}

export interface SandboxedTestSuiteAcceptanceCondition {
  requiredExitCode: number;
}

export type AcceptanceCondition =
  | HashEqualsAcceptanceCondition
  | SandboxedTestSuiteAcceptanceCondition;

export interface VerifierAuthorization {
  mode: "designated-key";
  verifierKeyId: string;
  verifierPubKey: string;
}

export interface Validity {
  notBefore: string;
  notAfter: string;
}

export interface ProviderAck {
  kid: string;
  sig: string;
}

export interface AcceptanceSpec {
  specVersion: "adp-acceptance/0.1";
  dealId: string;
  subjectHash: string;
  verificationMethod: VerificationMethod;
  acceptanceCondition: AcceptanceCondition;
  verifierAuthorization: VerifierAuthorization;
  validity: Validity;
  evidenceRequirements: string[];
  issuer: string;
  providerAck?: ProviderAck;
  signature: Signature;
}

export interface EvidenceRef {
  type: string;
  hash: string;
}

export type VerificationOutcome = "PASS" | "FAIL";

export interface VerificationResult {
  resultVersion: "adp-verification/0.1";
  dealId: string;
  acceptanceSpecHash: string;
  deliveryHash: string;
  verifierId: string;
  result: VerificationOutcome;
  evidenceRefs: EvidenceRef[];
  timestamp: string;
  nonce: string;
  signature: Signature;
}

export interface DealRecordEntry {
  type: string;
  hash: string;
}

export type DealOutcome = "SETTLED" | "REJECTED";

export interface DealRecord {
  recordVersion: "adp-record/0.1";
  dealId: string;
  entries: DealRecordEntry[];
  chainHash: string;
  outcome: DealOutcome;
}

/** §8 — minimal economically-relevant state machine. */
export type AdpState =
  | "CREATED"
  | "ACCEPTANCE_LOCKED"
  | "DELIVERED"
  | "VERIFIED_PASS"
  | "VERIFIED_FAIL"
  | "SETTLED"
  | "REJECTED";
