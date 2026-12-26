"""Manual consistency check of licence statements: live website/discovery vs repository vs package metadata.
Read-only. Usage: python tools/license_consistency.py [--repo PATH] [--offline]   (exit 1 on any contradiction)
Not a scheduled task; run before every release."""
import json, re, sys, tomllib
from pathlib import Path
REPO = Path(sys.argv[sys.argv.index("--repo")+1]) if "--repo" in sys.argv else Path(__file__).resolve().parent.parent
OFFLINE = "--offline" in sys.argv
NC = "LicenseRef-SKELO-NC-1.0"; fails = []
def check(ok, text):
    print(("PASS  " if ok else "FAIL  ") + text)
    if not ok: fails.append(text)
repo_terms = json.loads((REPO/"legal/terms.json").read_text(encoding="utf-8"))
summary_en = repo_terms["summary"]["en"]; ver = repo_terms["version"]
inv = json.loads((REPO/"legal/rights-inventory.json").read_text(encoding="utf-8"))
# 1 every file has exactly one licence; MIT only where declared
lic = {f: v["license"] for f, v in inv["files"].items()}
check(all(v in (NC, "MIT", "n/a (license text)") for v in lic.values()), "every inventoried file has exactly one known license")
check(all(l == "MIT" for f, l in lic.items() if f.startswith("sdk/")), "everything under sdk/ is MIT")
check(all(l == NC for f, l in lic.items() if f.startswith(("packages/","quickstart/")) and "/canonical.py" not in f and "/crypto.py" not in f), "packages and quickstart are non-commercial except the 4 named MIT files")
mit_in_pkg = sorted(f for f, l in lic.items() if l == "MIT" and not f.startswith("sdk/"))
check(mit_in_pkg == sorted(["packages/python/src/adp/canonical.py","packages/python/src/adp/crypto.py","quickstart/lib/python/adp/canonical.py","quickstart/lib/python/adp/crypto.py"]), "MIT files outside sdk/ are exactly the byte-identical four")
# 2 REUSE.toml mentions same ids
reuse = tomllib.loads((REPO/"REUSE.toml").read_text(encoding="utf-8"))
check({a["SPDX-License-Identifier"] for a in reuse["annotations"]} == {NC, "MIT"}, "REUSE.toml uses exactly the ids MIT and " + NC)
# 3 repo docs carry the same sentence, no stale phrases
stale = re.compile(r"(licen[cs]e terms (?:remain )?(?:are )?(?:not yet )?(?:undecided|decided)|Commercial use requires (?:prior )?express(?: prior)? approval|isolated synthetic (?:tests|testing) are free|no permission beyond reading)", re.I)
bad = []
for f in list(REPO.glob("docs/*.md")) + [REPO/"README.md", REPO/"SUPPORT.md"]:
    if f.is_file() and stale.search(f.read_text(encoding="utf-8")): bad.append(f.name)
check(not bad, "no stale license sentences in README/docs " + str(bad))
check(summary_en in (REPO/"README.md").read_text(encoding="utf-8"), "README carries the canonical sentence")
check(f"Version {ver}" in (REPO/"docs/service-terms-v1.md").read_text(encoding="utf-8"), "service terms document is version " + ver)
# 4 package metadata
py = tomllib.loads((REPO/"packages/python/pyproject.toml").read_text(encoding="utf-8"))["project"]
check(py.get("license") == f"{NC} AND MIT", "python package license expression")
pj = json.loads((REPO/"packages/typescript/package.json").read_text(encoding="utf-8"))
check(pj.get("license") == "SEE LICENSE IN LICENSE" and "NOTICE" in pj["files"], "npm package license field + NOTICE shipped")
for pkg in ("python","typescript"):
    check((REPO/f"packages/{pkg}/LICENSE").read_text(encoding="utf-8").split("\n")[0].startswith("# SKELO ADP Non-Commercial License 1.0"), f"{pkg} package LICENSE is the NC license")
# 5 live (optional)
if not OFFLINE:
    import urllib.request
    def get(u): return urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent":"adp-license-check"}), timeout=20).read().decode("utf-8")
    live = json.loads(get("https://iamskelo.com/adp/terms.json"))
    check(live == repo_terms, "live terms.json equals legal/terms.json")
    adp = json.loads(get("https://iamskelo.com/.well-known/adp.json"))
    sp = adp["servicePolicy"]
    check(sp["version"] == ver and sp["summary"] == summary_en and sp["commercialUse"] == repo_terms["hostedService"]["commercialUse"], "adp.json servicePolicy equals terms.json")
    check(adp["licenses"]["MIT"]["commercialUseAllowed"] is True and NC in adp["licenses"] and adp["sdkNonCommercial"]["license"] == NC, "adp.json license blocks")
    card = json.loads(get("https://iamskelo.com/.well-known/agent-card.json"))
    check(summary_en in card["description"] and card["capabilities"]["extensions"][0]["params"]["policyVersion"] == ver, "agent card text and policyVersion")
    oa = json.loads(get("https://iamskelo.com/adp/openapi.json"))
    check(summary_en in oa["info"]["description"], "openapi description")
    html = get("https://iamskelo.com/adp/terms")
    check(f"Version {ver}" in html and summary_en.replace("'", "&#x27;") in html, "terms page version and sentence")
    check(summary_en in get("https://iamskelo.com/adp/connect.html"), "connect page sentence")
print("RESULT:", "OK" if not fails else f"{len(fails)} contradiction(s)")
sys.exit(1 if fails else 0)
