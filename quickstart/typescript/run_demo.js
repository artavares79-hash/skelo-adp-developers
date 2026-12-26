// Payment-free agreement between two AI agents with ADP v0.1.2 - Node.js version of python/run_demo.py (same steps, same file names, same record).
//
//   node typescript/run_demo.js                                  # happy path -> out-node/happy/
//   node typescript/run_demo.js --scenario reject-wrong-delivery
//   node typescript/run_demo.js --list
//
// Agent A (requester) wants a job done, Agent B (provider) does it. No wallet, no money, no AP2/x402, no network. They only exchange JSON files.
"use strict";
const { adp, fs, path, ROOT, readJson, writeJson, utc, objectHash, newKey, signObject, signStatement, TASK_INPUT, solve, crypto } = require("./common");

const SCENARIOS = {
  happy: "Everything correct: the result is accepted and a closing record is written.",
  "reject-wrong-delivery": "B delivers a wrong total: the verifier signs FAIL, the result is rejected, a REJECTED record is written.",
  "missing-evidence": "The verifier signs PASS but leaves out the required check-log evidence: release is refused (deal stays open).",
  "forged-countersignature": "Someone other than B signs the countersignature: A refuses to start the deal.",
};

function run(scenario, outDir) {
  fs.mkdirSync(outDir, { recursive: true });
  for (const f of fs.readdirSync(outDir)) fs.unlinkSync(path.join(outDir, f));
  const now = new Date(Math.floor(Date.now() / 1000) * 1000);
  const dealId = crypto.randomUUID();
  const A = newKey("agent:requester.example"), B = newKey("agent:provider.example"), V = newKey("agent:requester-verifier.example"), stranger = newKey("agent:stranger.example");
  const log = [];
  const say = (t) => { log.push(t); console.log(t); };
  const state = new adp.DealStateMachine();
  writeJson(path.join(outDir, "public_keys.json"), { requester: { kid: A.kid, publicKey: A.publicKey }, provider: { kid: B.kid, publicKey: B.publicKey }, verifier: { kid: V.kid, publicKey: V.publicKey } });

  // 1. A: authorisation statement
  const statement = { dealId, grantedBy: A.kid, scope: "normalise-invoice-lines:v1", note: "Agent A authorises this single job." };
  writeJson(path.join(outDir, "00_authorization.json"), { statement, signature: signStatement(statement, A) });
  say(`[1] A signed an authorisation statement for deal ${dealId}`);

  // 2. A: freeze the terms BEFORE any work
  const expected = solve(TASK_INPUT);
  const unsigned = {
    specVersion: "adp-acceptance/0.1", dealId, subjectHash: objectHash({ task: "normalise-invoice-lines:v1", input: TASK_INPUT }),
    verificationMethod: { type: "hash-equals", algorithm: "sha-256", canonicalization: "JCS-RFC8785" },
    acceptanceCondition: { expectedHash: objectHash(expected) },
    verifierAuthorization: { mode: "designated-key", verifierKeyId: V.kid, verifierPubKey: V.publicKey },
    validity: { notBefore: utc(new Date(now - 60e3)), notAfter: utc(new Date(+now + 3600e3)) },
    evidenceRequirements: ["delivery-hash", "check-log"], issuer: A.kid,
  };
  const spec = { ...unsigned, signature: signObject(unsigned, A) };
  writeJson(path.join(outDir, "01_proposal.json"), spec);
  const specHash = adp.acceptanceSpecHash(spec);
  say(`[2] A froze the terms (acceptanceSpecHash ${specHash.slice(0, 16)}...)`);

  // 3. B: review the terms and countersign (providerAck = B's signature over exactly these terms)
  const proposal = readJson(path.join(outDir, "01_proposal.json"));
  adp.verifyObjectSignature(proposal, new adp.StaticKeyResolver({ [A.kid]: A.publicKey }));            // throws if A's signature is invalid
  let agreement = adp.signProviderAck(proposal, B.kid, B.seedHex, B.publicKey);
  if (scenario === "forged-countersignature") agreement = { ...proposal, providerAck: { kid: B.kid, sig: signStatement({ not: "the terms" }, stranger).sig } };
  writeJson(path.join(outDir, "02_agreement.json"), agreement);
  agreement = readJson(path.join(outDir, "02_agreement.json"));
  if (!adp.verifyProviderAck(agreement, B.publicKey)) {
    say("[3] A REFUSES: the countersignature does not verify against B's key - the deal is not started");
    writeJson(path.join(outDir, "07_decision.json"), { decision: "NOT_STARTED", reason: "providerAck invalid", state: state.current });
    writeJson(path.join(outDir, "scenario.json"), { scenario, dealId, log });
    return { scenario, decision: "NOT_STARTED", outcome: null };
  }
  state.transitionTo("ACCEPTANCE_LOCKED");
  say("[3] B countersigned; the terms are locked (ACCEPTANCE_LOCKED)");

  // 4./5. input -> B works -> delivery
  writeJson(path.join(outDir, "03_input.json"), { dealId, input: TASK_INPUT });
  let result = solve(readJson(path.join(outDir, "03_input.json")).input);
  if (scenario === "reject-wrong-delivery") result = { ...result, totalCents: result.totalCents + 1 };
  writeJson(path.join(outDir, "04_delivery.json"), { dealId, result });
  const delivery = readJson(path.join(outDir, "04_delivery.json"));
  const deliveryHash = objectHash(delivery.result);
  state.transitionTo("DELIVERED");
  say(`[4] A sent the input, [5] B delivered a result (hash ${deliveryHash.slice(0, 16)}...)`);

  // 6. A's verifier re-checks and signs the verdict
  const equal = deliveryHash === agreement.acceptanceCondition.expectedHash;
  const checkLog = { check: "hash-equals", dealId, deliveryHash, expectedHash: agreement.acceptanceCondition.expectedHash, equal };
  writeJson(path.join(outDir, "05_check_log.json"), checkLog);
  let refs = [{ type: "delivery-hash", hash: deliveryHash }, { type: "check-log", hash: objectHash(checkLog) }];
  if (scenario === "missing-evidence") refs = [refs[0]];
  const vrUnsigned = {
    resultVersion: "adp-verification/0.1", dealId, acceptanceSpecHash: specHash, deliveryHash, verifierId: V.kid, result: equal ? "PASS" : "FAIL",
    evidenceRefs: refs, timestamp: utc(new Date(+now + 5e3)), nonce: crypto.randomUUID(),
  };
  writeJson(path.join(outDir, "06_verification.json"), { ...vrUnsigned, signature: signObject(vrUnsigned, V) });
  const vr = readJson(path.join(outDir, "06_verification.json"));
  say(`[6] verifier signed ${vr.result} with ${vr.evidenceRefs.length} evidence reference(s)`);

  // 7. A applies the release rule (the reference engine). Invalid situations throw a named AdpError; evidence/FAIL give a DENIED decision.
  const ledger = new adp.AdpLedger();
  let verdict, reason, decisionObj;
  try {
    ledger.checkAndRecordNonce(vr.dealId, vr.verifierId, vr.nonce);                       // replay protection for the verifier's nonce (spec 4.6)
    const d = adp.evaluateSettlement({ spec: agreement, vr, mandateBoundAcceptanceSpecHash: specHash, deliveryIsReferenceable: vr.deliveryHash === deliveryHash,
      issuerKeyResolver: new adp.StaticKeyResolver({ [A.kid]: A.publicKey }), ledger, requireProviderAck: B.publicKey });
    decisionObj = d; verdict = d.decision; reason = d.reason || "all conditions satisfied";
  } catch (e) { verdict = "ERROR"; reason = `${e.code || e.name}: ${e.message}`; }
  say(`[7] release decision: ${verdict} - ${reason}`);

  // 8. closing record
  let outcome = null;
  if (verdict === "ALLOWED") { state.transitionTo("VERIFIED_PASS"); state.transitionTo("SETTLED", decisionObj); outcome = "SETTLED"; }   // SETTLED only together with the engine's ALLOWED result

  else if (verdict === "DENIED" && vr.result === "FAIL") { state.transitionTo("VERIFIED_FAIL"); state.transitionTo("REJECTED"); outcome = "REJECTED"; }
  if (outcome) {
    const record = adp.buildDealRecord(dealId, [
      { type: "adp.acceptance_spec", hash: specHash },
      { type: "adp.verification_result", hash: adp.verificationResultHash(vr) },
      { type: "a2a.artifact", hash: deliveryHash },
      { type: "adp.owner_authorization", hash: objectHash(statement) },
      { type: "adp.provider_ack", hash: objectHash(agreement.providerAck) },
    ], outcome, outcome === "SETTLED" ? { verificationResult: vr, verifierPubKey: agreement.verifierAuthorization.verifierPubKey } : undefined);   // SETTLED carries the signed PASS as proof
    writeJson(path.join(outDir, "08_record.json"), record);
    say(`[8] closing record written: ${outcome}, chainHash ${record.chainHash.slice(0, 16)}...`);
  } else say("[8] no closing record: the deal stays open (release refused)");
  writeJson(path.join(outDir, "07_decision.json"), { decision: verdict, reason, state: state.current });
  writeJson(path.join(outDir, "scenario.json"), { scenario, dealId, log });
  return { scenario, decision: verdict, outcome };
}

const args = process.argv.slice(2);
if (args.includes("--list")) { for (const [k, v] of Object.entries(SCENARIOS)) console.log(k.padEnd(26), v); process.exit(0); }
const scenario = args.includes("--scenario") ? args[args.indexOf("--scenario") + 1] : "happy";
if (!SCENARIOS[scenario]) { console.error("unknown scenario; try --list"); process.exit(2); }
const out = args.includes("--out") ? args[args.indexOf("--out") + 1] : path.join(ROOT, "out-node", scenario);
run(scenario, out);
console.log(`\nExchange files are in ${out}\nNext: node typescript/verify_independent.js "${out}"`);
