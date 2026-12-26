"""Builds the ADP packages from this repository and PROVES them in clean environments. Nothing is published anywhere; outputs go to ./dist.

    python scripts/build_and_verify.py

Needs: Python >= 3.10 with `venv`, Node.js >= 22.5 (durable ledger tests), npm.
TypeScript compiler: run `npm install` inside packages/typescript once (dev dependency), or point ADP_TSC at a tsc.js.
"""
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "packages"
VECTORS = PKG / "python" / "tests" / "data" / "t3-payment-free-vectors.json"
QUICKSTART = ROOT / "quickstart"
DIST = ROOT / "dist"
NODE = shutil.which("node")
NPM = shutil.which("npm")
results = []


def check(ok, text):
    results.append(bool(ok))
    print(("PASS  " if ok else "FAIL  ") + text, flush=True)
    return ok


def rmtree(path):
    shutil.rmtree(path, onerror=lambda f, p, e: (os.chmod(p, stat.S_IWRITE), f(p)), ignore_errors=False) if Path(path).exists() else None


def run(cmd, cwd=None, env=None, timeout=900):
    done = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return done.returncode, done.stdout + done.stderr


def venv_python(venv):
    return venv / ("Scripts" if sys.platform == "win32" else "bin") / ("python.exe" if sys.platform == "win32" else "python")


def replace_once(text, old, new, label):
    assert text.count(old) == 1, f"{label}: expected exactly one {old!r}, found {text.count(old)}"
    return text.replace(old, new)


def sync():
    py = PKG / "python"
    versions = {
        "pyproject": re.search(r'^version = "([^"]+)"', (py / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1),
        "adp.__version__": re.search(r'__version__ = "([^"]+)"', (py / "src" / "adp" / "__init__.py").read_text(encoding="utf-8")).group(1),
        "package.json": json.loads((PKG / "typescript" / "package.json").read_text(encoding="utf-8"))["version"],
        "CHANGELOG": re.search(r"^## \[([^\]]+)\]", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M).group(1),
    }
    check(len(set(versions.values())) == 1, f"version numbers agree everywhere: {versions}")
    check((py / "src" / "adp" / "__init__.py").exists() and (py / "tests" / "conftest.py").exists() and (PKG / "typescript" / "src" / "index.ts").exists(), "package sources present in the repository")


def normalize_sdist(path, epoch):
    """Make the sdist byte-reproducible: fixed entry mtimes, ownership and order, fixed gzip header time (the content of every file is untouched)."""
    import gzip, io
    src = tarfile.open(path, "r:gz")
    members = sorted(src.getmembers(), key=lambda m: m.name)
    data = {m.name: (src.extractfile(m).read() if m.isfile() else None) for m in members}
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as out:
        for m in members:
            m.mtime, m.uid, m.gid, m.uname, m.gname = int(epoch), 0, 0, "", ""
            m.pax_headers = {}
            out.addfile(m, io.BytesIO(data[m.name]) if data[m.name] is not None else None)
    src.close()
    with open(path, "wb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=int(epoch), compresslevel=9) as gz:
            gz.write(raw.getvalue())

# ------------------------------------------------------------------------------------------------------------------------ 2. build
def build():
    rmtree(DIST)
    DIST.mkdir()
    ts = PKG / "typescript"
    rmtree(ts / "dist")
    tsc = os.environ.get("ADP_TSC")
    if tsc:
        cmd = [NODE, tsc, "-p", str(ts / "tsconfig.json")]
        types = Path(os.environ.get("ADP_TYPEROOTS", ""))
        if types.name: cmd += ["--typeRoots", str(types)]
    else:
        # Never let npm fetch a compiler: `npm exec --no-install` is ignored by newer npm and then downloads the unrelated package "tsc".
        local = ts / "node_modules" / "typescript" / "lib" / "tsc.js"
        cmd = [NODE, str(local), "-p", str(ts / "tsconfig.json")] if local.exists() else [sys.executable, "-c", "import sys;sys.exit('typescript compiler not found: run npm install in packages/typescript or set ADP_TSC')"]
    code, out = run(cmd, cwd=ts)
    check(code == 0 and (ts / "dist" / "index.js").exists(), "TypeScript package compiles (dist/index.js + .d.ts)" + ("" if code == 0 else "\n" + out[-600:]))
    code, out = run([NPM, "pack", "--pack-destination", str(DIST), "--ignore-scripts"], cwd=ts)
    tgz = next(DIST.glob("agent-deal-protocol-*.tgz"), None)
    check(code == 0 and tgz is not None, f"npm pack -> {tgz.name if tgz else out[-300:]}")
    build_env = Path(tempfile.mkdtemp(prefix="adp-buildenv-"))
    try:
        run([sys.executable, "-m", "venv", str(build_env)])
        bpy = venv_python(build_env)
        code, out = run([str(bpy), "-m", "pip", "install", "--quiet", "build"])
        check(code == 0, "build tooling installed in a throw-away venv")
        py = PKG / "python"
        rmtree(py / "dist"); rmtree(py / "build")
        # reproducible archives: fixed timestamp inside wheel/sdist (override with SOURCE_DATE_EPOCH if you build a later revision)
        code, out = run([str(bpy), "-m", "build", "--outdir", str(DIST), str(py)], env={**os.environ, "SOURCE_DATE_EPOCH": os.environ.get("SOURCE_DATE_EPOCH", "1798070400")})
        check(code == 0, "python -m build (sdist + wheel)" + ("" if code == 0 else "\n" + out[-800:]))
        if code == 0:
            for sd in DIST.glob("agent_deal_protocol-*.tar.gz"):
                normalize_sdist(sd, os.environ.get("SOURCE_DATE_EPOCH", "1798070400"))
    finally:
        rmtree(build_env)
        for leftover in (PKG / "python" / "build",):
            rmtree(leftover)
        for egg in (PKG / "python" / "src").glob("*.egg-info"):
            rmtree(egg)


# ------------------------------------------------------------------------------------------------------------------------ 3. inspect contents
def inspect():
    wheel = next(DIST.glob("agent_deal_protocol-*.whl"))
    sdist = next(DIST.glob("agent_deal_protocol-*.tar.gz"))
    tgz = next(DIST.glob("agent-deal-protocol-*.tgz"))
    with zipfile.ZipFile(wheel) as z:
        names = z.namelist()
        meta = z.read(next(n for n in names if n.endswith("METADATA"))).decode()
    modules = {n.split("/")[-1] for n in names if n.startswith("adp/") and n.endswith(".py")}
    check(modules == {"__init__.py", "canonical.py", "crypto.py", "dealrecord.py", "errors.py", "models.py", "persistence.py", "settlement.py", "state_machine.py"}, f"wheel contains exactly the 9 library modules: {sorted(modules)}")
    check("adp/py.typed" in names and not any("tests" in n or "__pycache__" in n for n in names), "wheel ships py.typed and no tests/caches")
    check("Name: agent-deal-protocol" in meta and "Version: 0.1.2" in meta and "Requires-Dist: cryptography>=42" in meta and "Requires-Python: >=3.10" in meta, "wheel metadata: name, version 0.1.2, dependency cryptography>=42, Python>=3.10")
    with tarfile.open(sdist) as t:
        snames = t.getnames()
    check(any(n.endswith("tests/test_vectors.py") for n in snames) and any(n.endswith("tests/data/t3-payment-free-vectors.json") for n in snames), "sdist includes the conformance tests and the shared vectors")
    with tarfile.open(tgz) as t:
        tnames = t.getnames()
        pkg = json.load(t.extractfile("package/package.json"))
    check(sorted(n for n in tnames if n.endswith(".js")) == sorted(f"package/dist/{m}.js" for m in ["canonical", "crypto", "dealRecord", "errors", "index", "keyResolver", "objects", "persistence", "settlement", "stateMachine", "types"]),
          "npm tarball contains exactly the 11 compiled modules (.js) ")
    check(all(f"package/dist/{m}.d.ts" in tnames for m in ["index", "settlement", "persistence", "types"]) and not any("/src/" in n or "/test" in n or "node_modules" in n for n in tnames), "npm tarball ships type declarations, no sources/tests/node_modules")
    check(pkg["name"] == "agent-deal-protocol" and pkg["version"] == "0.1.2" and pkg.get("dependencies", {}) == {} and pkg["main"] == "dist/index.js", "npm metadata: name, version 0.1.2, ZERO runtime dependencies")
    check(any(n.endswith("/LICENSE") or n.endswith(".dist-info/licenses/LICENSE") for n in names) and "package/LICENSE" in tnames and "package/NOTICE" in tnames, "non-commercial LICENSE + NOTICE are shipped in wheel and npm tarball")
    sizes = {p.name: p.stat().st_size for p in DIST.iterdir()}
    print("      sizes:", sizes)
    (DIST / "SHA256SUMS.txt").write_text("".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(DIST.iterdir()) if p.name != "SHA256SUMS.txt"), encoding="utf-8")


# ------------------------------------------------------------------------------------------------------------------------ 4. install into clean environments and test
def install_and_test():
    work = Path(tempfile.mkdtemp(prefix="adp-installed-"))
    try:
        venv = work / "venv"
        run([sys.executable, "-m", "venv", str(venv)])
        vpy = venv_python(venv)
        wheel = next(DIST.glob("agent_deal_protocol-*.whl"))
        code, out = run([str(vpy), "-m", "pip", "install", "--quiet", str(wheel), "pytest"])
        check(code == 0, "pip install <wheel> (+ pytest) in a clean venv" + ("" if code == 0 else "\n" + out[-500:]))
        code, out = run([str(vpy), "-c", "import adp, sys; print(adp.__version__, adp.__file__)"], cwd=work)
        check(code == 0 and out.startswith("0.1.2") and "site-packages" in out, f"`import adp` resolves to the INSTALLED package ({out.strip()[:90]})")
        # conformance + persistence tests against the installed package (copy of tests only; nothing from the source tree is importable)
        tests = work / "tests"
        shutil.copytree(PKG / "python" / "tests", tests)
        (work / "artifacts").mkdir()
        code, out = run([str(vpy), "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-W", "error", str(tests)], cwd=work)
        summary = out.strip().splitlines()[-1] if out.strip() else ""
        check(code == 0, f"Python conformance + persistence tests against the installed wheel: {summary}")
        # npm: clean project, install tarball, run the compiled reference tests with the import rewritten to the package name
        proj = work / "node-project"
        proj.mkdir()
        (proj / "package.json").write_text('{"name":"consumer","version":"1.0.0","private":true}', encoding="utf-8")
        tgz = next(DIST.glob("agent-deal-protocol-*.tgz"))
        code, out = run([NPM, "install", "--no-audit", "--no-fund", "--silent", str(tgz)], cwd=proj)
        check(code == 0 and (proj / "node_modules" / "agent-deal-protocol" / "dist" / "index.js").exists(), "npm install <tarball> in a clean project" + ("" if code == 0 else "\n" + out[-400:]))
        t = proj / "test"
        shutil.copytree(PKG / "typescript" / "test", t)
        (proj / "vectors").mkdir()
        shutil.copy2(VECTORS, proj / "vectors" / VECTORS.name)
        leftovers = [f.name for f in t.glob("*.js") if "../src" in f.read_text(encoding="utf-8")]
        check(not leftovers, "no test imports the source tree any more" + (f" (still: {leftovers})" if leftovers else ""))
        code, out = run([NODE, "--no-warnings", "--test", *[str(f) for f in sorted(t.glob("*.js"))]], cwd=proj)
        m = re.search(r"tests (\d+)", out), re.search(r"pass (\d+)", out), re.search(r"fail (\d+)", out)
        check(code == 0 and m[2] and m[2].group(1) == m[0].group(1) and m[2].group(1) != "0" and m[1].group(1) == "0" if False else (code == 0 and m[0] and m[2] and m[2].group(1) == "0"),
              f"TypeScript conformance + persistence tests against the installed tarball: {m[0].group(0) if m[0] else '?'}, {m[1].group(0) if m[1] else '?'}, {m[2].group(0) if m[2] else '?'}")
        return venv, proj, work
    except Exception:
        rmtree(work)
        raise


def quickstart_with_installed(venv, proj):
    """Runs the quickstart's own tests with ADP_QUICKSTART_LIB=installed, in a COPY of the quickstart that contains NO lib/ folder at all."""
    work = Path(tempfile.mkdtemp(prefix="adp-quickstart-installed-"))
    try:
        qs = work / "adp-quickstart"
        shutil.copytree(QUICKSTART, qs, ignore=shutil.ignore_patterns("out", "out-node", "__pycache__", "lib"))
        shutil.copytree(proj / "node_modules", qs / "node_modules")
        vpy = venv_python(venv)
        env = dict(os.environ, ADP_QUICKSTART_LIB="installed", PYTHONDONTWRITEBYTECODE="1")
        code, out = run([str(vpy), "-B", str(qs / "tests" / "test_quickstart.py")], cwd=qs, env=env)
        tail = [l for l in out.strip().splitlines() if l.startswith(("Ran", "OK", "FAILED"))]
        check(code == 0 and any(l.startswith("OK") for l in tail), f"quickstart Python suite on the INSTALLED packages (no lib/ folder): {' | '.join(tail)}")
        code, out = run([NODE, "--no-warnings", "--test", str(qs / "tests" / "test_quickstart.js")], cwd=qs, env=env)
        m = re.search(r"pass (\d+)", out), re.search(r"fail (\d+)", out)
        check(code == 0 and m[1] and m[1].group(1) == "0", f"quickstart Node suite on the INSTALLED package: pass {m[0].group(1) if m[0] else '?'}, fail {m[1].group(1) if m[1] else '?'}")
        code, out = run([str(vpy), "-B", str(qs / "python" / "run_demo.py"), "--out", str(work / "o1")], cwd=qs, env=env)
        code2, out2 = run([NODE, str(qs / "typescript" / "verify_independent.js"), str(work / "o1")], cwd=qs, env=env)
        check(code == 0 and code2 == 0 and "VALID_ACCEPTED" in out2, "installed Python writes a deal, installed Node verifies it independently")
    finally:
        rmtree(work)


if __name__ == "__main__":
    stage = sys.argv[1] if len(sys.argv) > 1 else "all"
    sync()
    build()
    inspect()
    venv, proj, workdir = install_and_test()
    try:
        quickstart_with_installed(venv, proj)
    finally:
        rmtree(workdir)
    print(f"\n{sum(results)}/{len(results)} checks passed")
    sys.exit(0 if all(results) else 1)
