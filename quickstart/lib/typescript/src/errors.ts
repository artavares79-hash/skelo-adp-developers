/** ADP Error Model — §9. Exactly nine codes, no sub-codes, no hierarchy. */
export type AdpErrorCode =
  | "INVALID_SIGNATURE"
  | "UNKNOWN_DEAL"
  | "DEAL_ID_COLLISION"
  | "ACCEPTANCE_SPEC_MISMATCH"
  | "UNAUTHORIZED_VERIFIER"
  | "DELIVERY_HASH_MISMATCH"
  | "VERIFICATION_EXPIRED"
  | "ALREADY_SETTLED"
  | "CANONICALIZATION_ERROR";

export class AdpError extends Error {
  readonly code: AdpErrorCode;
  constructor(code: AdpErrorCode, message?: string) {
    super(message ?? code);
    this.name = "AdpError";
    this.code = code;
  }
}
