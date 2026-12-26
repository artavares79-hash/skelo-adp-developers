import { AdpError } from "./errors";
import { AdpLedger, NonceReplayError } from "./settlement";

/**
 * OPTIONAL durable replay / consumption state for the TypeScript reference implementation (SQLite via Node's built-in `node:sqlite`,
 * Node >= 22.5; loaded lazily, so the rest of the library still works on Node 18+).
 *
 * `PersistentLedger` is a drop-in subclass of `AdpLedger` with the SAME decisions and errors; only the state lives in a database file that several
 * processes - and the Python reference implementation (`adp.persistence`, identical schema) - may share.
 *
 * Guarantees: nonce uniqueness per (dealId, verifierId); one-time consumption per (dealId, acceptanceSpecHash) through an atomic INSERT
 * (exactly one claimant wins, also across processes); crash safety (WAL, synchronous=FULL). `evaluateSettlement` marks a deal settled just before it
 * returns ALLOWED, which is the *claim*; call `completeRelease` after the real release, or `abandonRelease` if an operator establishes that the release did
 * not happen. A claim that is neither completed nor abandoned stays in doubt and refuses every other claimant.
 */
const SCHEMA_VERSION = "1";
const SCHEMA = `
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS nonces (
    deal_id TEXT NOT NULL, verifier_id TEXT NOT NULL, nonce TEXT NOT NULL, seen_at REAL NOT NULL,
    PRIMARY KEY (deal_id, verifier_id, nonce)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS releases (
    deal_id TEXT NOT NULL, spec_hash TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('claimed', 'completed', 'abandoned')),
    claimant TEXT NOT NULL, claimed_at REAL NOT NULL, finished_at REAL, outcome TEXT, note TEXT,
    PRIMARY KEY (deal_id, spec_hash)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS deal_bindings (deal_id TEXT PRIMARY KEY, binding TEXT NOT NULL);
`;

export interface InDoubtRelease {
  dealId: string;
  specHash: string;
  claimant: string;
  claimedAt: number;
}

export class PersistentLedger extends AdpLedger {
  private readonly db: any;

  constructor(path: string, busyTimeoutMs = 30000) {
    super();
    // eslint-disable-next-line @typescript-eslint/no-var-requires
    const { DatabaseSync } = require("node:sqlite");
    this.db = new DatabaseSync(path);
    this.db.exec(`PRAGMA busy_timeout=${busyTimeoutMs}; PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;`);
    this.db.exec(SCHEMA);
    this.db.prepare("INSERT OR IGNORE INTO meta VALUES ('schema_version', ?)").run(SCHEMA_VERSION);
    const found = this.db.prepare("SELECT value FROM meta WHERE key='schema_version'").get().value;
    if (found !== SCHEMA_VERSION) throw new Error(`unsupported state schema version ${found} (this library knows ${SCHEMA_VERSION})`);
  }

  close(): void {
    this.db.close();
  }

  /** §2.3 — durable binding of dealId to (parties, acceptanceSpecHash). */
  override bindDealId(dealId: string, requesterKeyId: string, providerKeyId: string, specHash: string): void {
    const tuple = JSON.stringify([requesterKeyId, providerKeyId, specHash]); // JSON, not NUL-joined: SQLite text is cut at NUL
    this.db.prepare("INSERT OR IGNORE INTO deal_bindings VALUES (?, ?)").run(dealId, tuple);
    const existing = this.db.prepare("SELECT binding FROM deal_bindings WHERE deal_id=?").get(dealId).binding;
    if (existing !== tuple) throw new AdpError("DEAL_ID_COLLISION", `dealId ${dealId} already bound to a different tuple`);
  }

  /** §4.6 — exactly one registration of a nonce wins; a repeat is discarded. */
  override checkAndRecordNonce(dealId: string, verifierId: string, nonce: string): void {
    const result = this.db.prepare("INSERT OR IGNORE INTO nonces VALUES (?, ?, ?, ?)").run(dealId, verifierId, nonce, Date.now() / 1000);
    if (Number(result.changes) !== 1) {
      throw new NonceReplayError(`nonce ${nonce} already seen for (dealId=${dealId}, verifierId=${verifierId})`);
    }
  }

  override isSettled(dealId: string, specHash: string): boolean {
    const row = this.db.prepare("SELECT state FROM releases WHERE deal_id=? AND spec_hash=?").get(dealId, specHash);
    return row !== undefined && (row.state === "claimed" || row.state === "completed");
  }

  /** §5.6 — the atomic CLAIM of the one-time consumption. Throws ALREADY_SETTLED for every caller except the single winner. */
  override markSettled(dealId: string, specHash: string): void {
    const claimant = `pid:${process.pid}`;
    const inserted = this.db.prepare("INSERT OR IGNORE INTO releases VALUES (?, ?, 'claimed', ?, ?, NULL, NULL, NULL)").run(dealId, specHash, claimant, Date.now() / 1000);
    if (Number(inserted.changes) === 1) return;
    const retaken = this.db
      .prepare("UPDATE releases SET state='claimed', claimant=?, claimed_at=?, finished_at=NULL, outcome=NULL WHERE deal_id=? AND spec_hash=? AND state='abandoned'")
      .run(claimant, Date.now() / 1000, dealId, specHash);
    if (Number(retaken.changes) !== 1) {
      throw new AdpError("ALREADY_SETTLED", `dealId ${dealId} / acceptanceSpecHash ${specHash} already settled`);
    }
  }

  completeRelease(dealId: string, specHash: string, outcome = "SETTLED"): boolean {
    const r = this.db.prepare("UPDATE releases SET state='completed', finished_at=?, outcome=? WHERE deal_id=? AND spec_hash=? AND state='claimed'").run(Date.now() / 1000, outcome, dealId, specHash);
    return Number(r.changes) === 1;
  }

  /** Operator decision: the claimed release did NOT happen. Only then may somebody claim it again. */
  abandonRelease(dealId: string, specHash: string, note = ""): boolean {
    const r = this.db.prepare("UPDATE releases SET state='abandoned', finished_at=?, note=? WHERE deal_id=? AND spec_hash=? AND state='claimed'").run(Date.now() / 1000, note, dealId, specHash);
    return Number(r.changes) === 1;
  }

  inDoubt(): InDoubtRelease[] {
    return this.db
      .prepare("SELECT deal_id, spec_hash, claimant, claimed_at FROM releases WHERE state='claimed' ORDER BY claimed_at")
      .all()
      .map((r: any) => ({ dealId: r.deal_id, specHash: r.spec_hash, claimant: r.claimant, claimedAt: r.claimed_at }));
  }

  integrityOk(): boolean {
    return this.db.prepare("PRAGMA integrity_check").get().integrity_check === "ok";
  }
}
