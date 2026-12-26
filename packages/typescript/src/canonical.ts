/**
 * RFC 8785 (JSON Canonicalization Scheme, JCS) — implemented directly from
 * the RFC text, not via JSON.stringify(obj) + sorted keys on a JS object
 * (which would silently reorder integer-like keys per the ECMAScript
 * property-enumeration rules and defeat determinism).
 *
 * Serialization is built as a string by hand, walking a pre-parsed JSON
 * value (the result of JSON.parse, i.e. plain JS values: null, boolean,
 * number, string, array, object).
 */

export class CanonicalizationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "CanonicalizationError";
  }
}

type JsonValue =
  | null
  | boolean
  | number
  | string
  | JsonValue[]
  | { [key: string]: JsonValue };

/** RFC 8785 §3.2.2.3 — ECMAScript Number::toString applied to a JSON number. */
function serializeNumber(n: number): string {
  if (Number.isNaN(n) || !Number.isFinite(n)) {
    throw new CanonicalizationError("NaN/Infinity is not a valid JSON number");
  }
  // JS's own number-to-string conversion IS the ECMAScript Number::toString
  // algorithm the RFC mandates. Integral doubles (e.g. 44.0, parsed as the
  // JS number 44) serialize as "44", never "44.0" — there is no distinct
  // "44.0" representation once a JSON number has been parsed into a JS
  // double, which is exactly the behavior RFC 8785 §3.2.2.3 requires.
  if (Object.is(n, -0)) {
    return "0";
  }
  return String(n);
}

/** RFC 8785 §3.2.2.2 — string serialization follows RFC 8259 escaping rules. */
function serializeString(s: string): string {
  return JSON.stringify(s);
}

/**
 * RFC 8785 §3.2.3 — object member names are sorted by comparing their
 * UTF-16 code unit sequences (i.e. plain code-unit-value comparison, not a
 * locale-aware or code-point comparison). Default JS string relational
 * operators already compare by UTF-16 code unit value, so a plain
 * lexicographic comparator on the raw strings is correct here.
 */
function compareUtf16CodeUnits(a: string, b: string): number {
  const len = Math.min(a.length, b.length);
  for (let i = 0; i < len; i++) {
    const ca = a.charCodeAt(i);
    const cb = b.charCodeAt(i);
    if (ca !== cb) return ca - cb;
  }
  return a.length - b.length;
}

function serializeValue(value: JsonValue): string {
  if (value === null) return "null";
  const t = typeof value;
  if (t === "boolean") return value ? "true" : "false";
  if (t === "number") return serializeNumber(value as number);
  if (t === "string") return serializeString(value as string);
  if (Array.isArray(value)) {
    return "[" + value.map(serializeValue).join(",") + "]";
  }
  if (t === "object") {
    const obj = value as { [key: string]: JsonValue };
    const keys = Object.keys(obj).sort(compareUtf16CodeUnits);
    const members = keys.map(
      (k) => serializeString(k) + ":" + serializeValue(obj[k])
    );
    return "{" + members.join(",") + "}";
  }
  throw new CanonicalizationError(`Unsupported JSON value type: ${t}`);
}

/** Canonicalizes an already-parsed JSON value (object/array/primitive) to a JCS string. */
export function canonicalizeValue(value: unknown): string {
  return serializeValue(value as JsonValue);
}

/** Canonicalizes a JSON value and returns its UTF-8 bytes. */
export function canonicalBytes(value: unknown): Buffer {
  return Buffer.from(canonicalizeValue(value), "utf8");
}

/** Deep-clones a plain object without the given top-level keys (e.g. "signature"). */
export function withoutKeys<T extends Record<string, unknown>>(
  obj: T,
  keys: string[]
): Record<string, unknown> {
  const copy: Record<string, unknown> = {};
  for (const k of Object.keys(obj)) {
    if (!keys.includes(k)) copy[k] = obj[k];
  }
  return copy;
}
