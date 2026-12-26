"""Does the README work for someone who has nothing but the folder?   python tests/check_readme.py

Simulates an outside developer: copies the package to a fresh temp directory (without any earlier output), creates a fresh virtual environment, installs the
documented requirement, then executes EVERY command shown in the README's ```console blocks, in order, and checks the documented results and numbers.
Finally the exchange folder is copied elsewhere and verified there, to prove the verification needs nothing but the files.
Exit code 0 = the documentation is reproducible."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
problems = []
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


def check(ok, text):
    print(("PASS  " if ok else "FAIL  ") + text)
    if not ok:
        problems.append(text)


def run(cmd, cwd, venv_python=None):
    cmd = list(cmd)
    if cmd[0] == "python":
        cmd[0] = str(venv_python or sys.executable)
    done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    return done.returncode, done.stdout + done.stderr


def main():
    work = Path(tempfile.mkdtemp(prefix="adp-outside-dev-"))
    try:
        pkg = work / "adp-quickstart"
        shutil.copytree(ROOT, pkg, ignore=shutil.ignore_patterns("out", "out-node", "__pycache__", "*.pyc"))
        # --- fresh environment with only the documented prerequisite -------------------------------------------------------------------------
        venv = work / "venv"
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True, capture_output=True)
        vpy = venv / ("Scripts" if sys.platform == "win32" else "bin") / ("python.exe" if sys.platform == "win32" else "python")
        code, out = run(["python", "-m", "pip", "install", "--quiet", "-r", "python/requirements.txt"], pkg, vpy)
        installed = code == 0
        check(installed, "pip install -r python/requirements.txt in a fresh venv" + ("" if installed else f" ({out.strip().splitlines()[-1][:100] if out.strip() else ''})"))
        if not installed:                               # offline machine: fall back to the interpreter that already has the documented package
            vpy = Path(sys.executable)
            print("      (no package index reachable - falling back to the current interpreter, which already has `cryptography`)")
        # --- every command in the README, in order ----------------------------------------------------------------------------------------------
        readme = (pkg / "README.md").read_text(encoding="utf-8")
        commands = [line[2:].strip() for block in re.findall(r"```console\n(.*?)```", readme, re.S) for line in block.splitlines() if line.startswith("$ ")]
        check(len(commands) >= 8, f"README contains {len(commands)} runnable commands")
        transcript = {}
        for command in commands:
            args = command.split()
            code, out = run(args, pkg, vpy)
            transcript[command] = out
            check(code == 0, f"$ {command}   (exit {code})")
        # --- documented results ---------------------------------------------------------------------------------------------------------------------
        check("VERDICT: VALID_ACCEPTED  (closing record: SETTLED)" in transcript["python python/verify_independent.py out/happy"], "Python verdict line exactly as documented")
        check("VERDICT: VALID_ACCEPTED  (closing record: SETTLED)" in transcript["node typescript/verify_independent.js out-node/happy"], "Node verdict line as documented")
        check("VALID_REJECTED" in transcript["python python/verify_independent.py out/reject-wrong-delivery"], "reject scenario verifies as VALID_REJECTED")
        check(transcript["python python/verify_independent.py out/happy"].count("PASS  ") == 14, "exactly 14 checks pass (as documented)")
        check("VERDICT: VALID_ACCEPTED" in transcript["node typescript/verify_independent.js out/happy"] and "VALID_ACCEPTED" in transcript["python python/verify_independent.py out-node/happy"],
              "each language verifies the other language's files")
        py_tests = transcript["python tests/test_quickstart.py"]
        check(re.search(r"Ran 27 tests", py_tests) is not None and "OK" in py_tests, "README says 27 Python tests: " + (re.search(r"Ran \d+ tests", py_tests).group(0) if re.search(r"Ran \d+ tests", py_tests) else "?"))
        node_tests = transcript["node --test tests/test_quickstart.js"]
        check(re.search(r"tests 15\b", node_tests) is not None and re.search(r"fail 0\b", node_tests) is not None, "README says 15 Node tests: " + (re.search(r"tests  \d+", node_tests).group(0) if re.search(r"tests  \d+", node_tests) else "?"))
        # --- the verification needs nothing but the files ---------------------------------------------------------------------------------------
        elsewhere = work / "someone-elses-machine"
        shutil.copytree(pkg / "out" / "happy", elsewhere / "exchange")
        shutil.copytree(pkg / "lib", elsewhere / "lib")
        shutil.copytree(pkg / "python", elsewhere / "python")
        shutil.copytree(pkg / "typescript", elsewhere / "typescript")
        code_p, out_p = run(["python", "python/verify_independent.py", "exchange"], elsewhere, vpy)
        code_n, out_n = run(["node", "typescript/verify_independent.js", "exchange"], elsewhere)
        check(code_p == 0 and code_n == 0, "exchange folder verifies on a second 'machine' with only the folder + library")
        # --- a manipulation is noticed there too ----------------------------------------------------------------------------------------------
        delivery = elsewhere / "exchange" / "04_delivery.json"
        data = json.loads(delivery.read_text())
        data["result"]["totalCents"] += 1
        delivery.write_text(json.dumps(data))
        code_p, out_p = run(["python", "python/verify_independent.py", "exchange"], elsewhere, vpy)
        code_n, out_n = run(["node", "typescript/verify_independent.js", "exchange"], elsewhere)
        check(code_p == 1 and code_n == 1 and "INVALID" in out_p and "INVALID" in out_n, "a one-cell manipulation is flagged INVALID by both verifiers (exit code 1)")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print("\n" + ("README is reproducible." if not problems else f"{len(problems)} problem(s): " + "; ".join(problems)))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
