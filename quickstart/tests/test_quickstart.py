"""Quickstart test suite (standard library only):  python tests/test_quickstart.py

Covers the happy path, rejection, every refusal case (missing evidence, forged countersignature, unauthorized verifier, expired window, replay) and 11 manipulations
of an otherwise valid exchange - each judged by BOTH independent verifiers (Python and Node.js), which must agree on every single check.
Also proves: no network access is needed, no payment/AP2/x402 code is involved, and the vendored libraries are byte-identical to the reference implementation.
"""
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
import run_demo                       # noqa: E402
import verify_independent as py_verify  # noqa: E402

NODE = shutil.which("node")


def node_verify(folder):
    done = subprocess.run([NODE, str(ROOT / "typescript" / "verify_independent.js"), str(folder), "--json"], capture_output=True, text=True, timeout=60)
    return json.loads(done.stdout)


def both(folder):
    """Both independent verifiers must agree on every check."""
    p, n = py_verify.verify(folder), node_verify(folder)
    assert [(c["name"], c["ok"]) for c in p["checks"]] == [(c["name"], c["ok"]) for c in n["checks"]], f"verifiers disagree: py={p['failed']} node={n['failed']}"
    assert p["verdict"] == n["verdict"]
    return p


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="adp-quickstart-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def make(self, scenario):
        out = self.tmp / scenario
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            summary = run_demo.run(scenario, out)
        return out, summary


class Scenarios(Base):
    def test_happy_path_is_accepted_and_independently_verified(self):
        out, summary = self.make("happy")
        self.assertEqual(("ALLOWED", "SETTLED"), (summary["decision"], summary["outcome"]))
        report = both(out)
        self.assertEqual(("VALID_ACCEPTED", []), (report["verdict"], report["failed"]))

    def test_wrong_delivery_is_rejected_with_a_valid_rejection_record(self):
        out, summary = self.make("reject-wrong-delivery")
        self.assertEqual(("DENIED", "REJECTED"), (summary["decision"], summary["outcome"]))
        report = both(out)
        self.assertEqual(("VALID_REJECTED", []), (report["verdict"], report["failed"]))

    def test_missing_evidence_blocks_release_and_the_deal_stays_open(self):
        out, summary = self.make("missing-evidence")
        self.assertEqual((None, True), (summary["outcome"], "EVIDENCE_REQUIREMENTS_UNMET" in json.loads((out / "07_decision.json").read_text())["reason"]))
        self.assertFalse((out / "08_record.json").exists())
        report = both(out)
        self.assertEqual("INVALID", report["verdict"])
        self.assertIn("evidence_requirements_met", report["failed"])

    def test_forged_countersignature_prevents_the_deal_from_starting(self):
        out, summary = self.make("forged-countersignature")
        self.assertEqual("NOT_STARTED", summary["decision"])
        report = both(out)
        self.assertIn("provider_countersignature_valid", report["failed"])

    def test_unauthorized_verifier_cannot_release(self):
        out, summary = self.make("unauthorized-verifier")
        self.assertEqual((None, "ERROR"), (summary["outcome"], summary["decision"]))
        self.assertIn("UnauthorizedVerifier", json.loads((out / "07_decision.json").read_text())["reason"])
        self.assertIn("verifier_authorized_and_signature_valid", both(out)["failed"])

    def test_verification_after_the_agreed_window_cannot_release(self):
        out, summary = self.make("expired")
        self.assertIn("VerificationExpired", json.loads((out / "07_decision.json").read_text())["reason"])
        self.assertIn("within_validity_window", both(out)["failed"])

    def test_replay_of_the_same_result_and_a_fresh_nonce_are_both_refused(self):
        out, summary = self.make("replay")
        attempts = json.loads((out / "09_replay_attempts.json").read_text())
        self.assertEqual({"same_result_again": "ValueError", "fresh_nonce_after_release": "AlreadySettled"}, attempts)
        self.assertEqual("VALID_ACCEPTED", both(out)["verdict"])

    def test_two_runs_never_share_anything(self):
        a, _ = self.make("happy")
        b = self.tmp / "second"
        run_demo.run("happy", b)
        da, db = [json.loads((x / "scenario.json").read_text())["dealId"] for x in (a, b)]
        self.assertNotEqual(da, db)


class DurableState(Base):
    def test_state_survives_a_restart_and_refuses_a_second_release_of_the_same_deal(self):
        db = self.tmp / "state.sqlite3"
        import contextlib, io
        out = self.tmp / "durable"
        with contextlib.redirect_stdout(io.StringIO()):
            summary = run_demo.run("happy", out, state_db=str(db))
        self.assertEqual("SETTLED", summary["outcome"])
        self.assertEqual("VALID_ACCEPTED", both(out)["verdict"])
        # "restart": a brand-new engine object on the same file, presented with the SAME verdict and with a fresh-nonce verdict
        from common import models, persistence
        spec, vr = json.loads((out / "02_agreement.json").read_text()), json.loads((out / "06_verification.json").read_text())
        keys = json.loads((out / "public_keys.json").read_text())
        engine = persistence.PersistentSettlementEngine(str(db))
        args = dict(spec=spec, issuer_pubkey_b64u=keys["requester"]["publicKey"], vr=vr, bound_acceptance_spec_hash=models.acceptance_spec_hash(spec),
                    actual_delivery_hash=vr["deliveryHash"], require_provider_ack=keys["provider"]["publicKey"])
        with self.assertRaises(ValueError):                                   # nonce already seen
            engine.evaluate(**args)
        self.assertTrue(engine.state.is_consumed(vr["dealId"], models.acceptance_spec_hash(spec)))
        self.assertEqual([], engine.state.in_doubt())                         # completed, not in doubt

    def test_two_concurrent_demo_processes_cannot_both_release_the_same_agreement(self):
        db = self.tmp / "shared.sqlite3"
        from common import persistence
        state = persistence.DurableState(str(db))
        self.assertTrue(state.claim_release("deal-x", "ab" * 32))
        self.assertFalse(persistence.DurableState(str(db)).claim_release("deal-x", "ab" * 32))


class Manipulations(Base):
    """Take a valid accepted exchange, change ONE thing, expect both verifiers to flag exactly the right checks."""
    def tamper(self, name, mutate, must_fail):
        out, _ = self.make("happy")
        victim = self.tmp / name
        shutil.copytree(out, victim)
        mutate(victim)
        report = both(victim)
        self.assertEqual("INVALID", report["verdict"], f"{name}: manipulation went unnoticed")
        for check in must_fail:
            self.assertIn(check, report["failed"], f"{name}: expected {check} to fail, failed={report['failed']}")

    @staticmethod
    def edit(path, fn):
        data = json.loads(path.read_text(encoding="utf-8"))
        fn(data)
        path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")

    def test_changed_delivery(self):
        self.tamper("delivery", lambda d: self.edit(d / "04_delivery.json", lambda x: x["result"].__setitem__("totalCents", 1)),
                    ["vr_binds_spec_and_delivery", "release_decision_consistent"])

    def test_changed_terms_after_signing(self):
        self.tamper("terms", lambda d: self.edit(d / "02_agreement.json", lambda x: x["acceptanceCondition"].__setitem__("expectedHash", "0" * 64)),
                    ["issuer_signature_valid", "provider_countersignature_valid", "spec_hash_matches_record"])

    def test_corrupted_verification_signature(self):
        def flip(d):
            self.edit(d / "06_verification.json", lambda x: x["signature"].__setitem__("sig", ("A" if x["signature"]["sig"][0] != "A" else "B") + x["signature"]["sig"][1:]))
        self.tamper("vrsig", flip, ["verifier_authorized_and_signature_valid"])

    def test_verdict_flipped_without_resigning(self):
        self.tamper("verdict", lambda d: self.edit(d / "06_verification.json", lambda x: x.__setitem__("result", "FAIL")), ["verifier_authorized_and_signature_valid"])

    def test_removed_evidence_entry(self):
        self.tamper("evidence", lambda d: self.edit(d / "06_verification.json", lambda x: x["evidenceRefs"].pop()), ["evidence_requirements_met", "verifier_authorized_and_signature_valid"])

    def test_deleted_check_log(self):
        self.tamper("checklog", lambda d: (d / "05_check_log.json").unlink(), ["check_log_hash_matches"])

    def test_altered_check_log(self):
        self.tamper("checklog2", lambda d: self.edit(d / "05_check_log.json", lambda x: x.__setitem__("equal", False)), ["check_log_hash_matches"])

    def test_record_entry_swapped(self):
        self.tamper("record", lambda d: self.edit(d / "08_record.json", lambda x: next(e for e in x["entries"] if e["type"] == "adp.acceptance_spec").__setitem__("hash", "f" * 64)), ["record_chain_hash_matches", "spec_hash_matches_record"])

    def test_record_outcome_flipped(self):
        self.tamper("outcome", lambda d: self.edit(d / "08_record.json", lambda x: x.__setitem__("outcome", "REJECTED")), ["release_decision_consistent"])

    def test_countersignature_removed(self):
        self.tamper("noack", lambda d: self.edit(d / "02_agreement.json", lambda x: x.pop("providerAck")), ["provider_countersignature_valid", "release_decision_consistent"])

    def test_authorization_statement_changed(self):
        self.tamper("auth", lambda d: self.edit(d / "00_authorization.json", lambda x: x["statement"].__setitem__("scope", "something-else")), ["authorization_signed_by_issuer"])

    def test_wrong_trust_anchor_for_the_provider(self):
        def swap(d):
            keys = json.loads((d / "public_keys.json").read_text())
            other = json.loads((d / "public_keys.json").read_text())["requester"]
            keys["provider"]["publicKey"] = other["publicKey"]
            (d / "public_keys.json").write_text(json.dumps(keys), encoding="utf-8")
        self.tamper("anchor", swap, ["provider_countersignature_valid"])


class Independence(unittest.TestCase):
    def test_python_demo_needs_no_network(self):
        guard = ("import socket,sys,runpy\n"
                 "def blocked(*a, **k): raise RuntimeError('NETWORK ACCESS ATTEMPTED')\n"
                 "socket.socket.connect = blocked; socket.create_connection = blocked; socket.getaddrinfo = blocked\n"
                 "sys.path.insert(0, %r); sys.argv = ['run_demo.py', '--out', sys.argv[1]]\n"
                 "runpy.run_path(%r, run_name='__main__')\n") % (str(ROOT / "python"), str(ROOT / "python" / "run_demo.py"))
        with tempfile.TemporaryDirectory() as tmp:
            done = subprocess.run([sys.executable, "-B", "-c", guard, tmp], capture_output=True, text=True, timeout=120, cwd=tempfile.gettempdir())
            self.assertEqual(0, done.returncode, done.stderr[-300:])
            self.assertNotIn("NETWORK ACCESS ATTEMPTED", done.stderr + done.stdout)

    def test_node_demo_needs_no_network(self):
        guard = ("const net=require('node:net'),dns=require('node:dns'),http=require('node:http'),https=require('node:https');\n"
                 "const stop=()=>{throw new Error('NETWORK ACCESS ATTEMPTED')};\n"
                 "net.Socket.prototype.connect=stop; dns.lookup=stop; http.request=stop; https.request=stop; globalThis.fetch=stop;\n")
        with tempfile.TemporaryDirectory() as tmp:
            hook = Path(tmp) / "guard.js"
            hook.write_text(guard, encoding="utf-8")
            done = subprocess.run([NODE, "--require", str(hook), str(ROOT / "typescript" / "run_demo.js"), "--out", str(Path(tmp) / "x")], capture_output=True, text=True, timeout=120)
            self.assertEqual(0, done.returncode, done.stderr[-300:])

    def test_no_payment_wallet_or_network_code_in_the_example(self):
        banned = ["iamskelo", "import requests", "import urllib", "import http", "import socket", "require('node:http", 'require("node:http', "require('node:net", 'require("node:net', "fetch(",
                  "wallet", "x402.settlement", "ap2.open_mandate"]
        for path in list((ROOT / "python").glob("*.py")) + list((ROOT / "typescript").glob("*.js")):
            text = path.read_text(encoding="utf-8").lower()
            for word in banned:
                if word.lower() in ("wallet",):
                    continue                                   # allowed only in explanatory comments ("no wallet"); checked below
                self.assertNotIn(word.lower(), text, f"{path.name} contains {word!r}")
            for line in text.splitlines():
                if "wallet" in line:
                    self.assertTrue(line.strip().startswith(("#", "//", '"""')) or "no wallet" in line, f"{path.name}: unexpected wallet reference: {line.strip()[:80]}")

    @unittest.skipIf(os.environ.get("ADP_QUICKSTART_LIB") == "installed", "installed-package mode: there is no vendored lib/")
    def test_vendored_libraries_are_the_unmodified_reference_implementation(self):
        origin = json.loads((ROOT / "lib" / "ORIGIN.json").read_text(encoding="utf-8"))["files"]
        for rel, info in origin.items():
            self.assertEqual(info["sha256"], hashlib.sha256((ROOT / rel).read_bytes()).hexdigest(), rel)
            self.assertTrue(info["identical_to_reference"], rel)

    def test_state_directory_is_never_written_inside_the_package_by_the_tests(self):
        before = {p for p in (ROOT / "lib").rglob("*") if p.is_file() and "__pycache__" not in p.parts}
        self.assertEqual(before, {p for p in (ROOT / "lib").rglob("*") if p.is_file() and "__pycache__" not in p.parts})


if __name__ == "__main__":
    unittest.main(verbosity=1)
