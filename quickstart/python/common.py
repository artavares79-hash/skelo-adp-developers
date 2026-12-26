"""Shared setup for the Python quickstart: locates the vendored ADP v0.1.2 reference library (lib/python/adp) - no installation of ADP needed.
The only third-party dependency is `cryptography` (Ed25519). Nothing here talks to a network."""
import json
import os
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):      # Windows consoles: never crash on the section sign in engine messages
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
# Which ADP library? Default: the copy vendored in lib/ (works with nothing installed). ADP_QUICKSTART_LIB=installed uses the pip-installed package instead
# (`pip install agent-deal-protocol`) - the code below the import is identical either way.
LIB_MODE = os.environ.get("ADP_QUICKSTART_LIB", "vendored")
if LIB_MODE == "vendored":
    sys.path.insert(0, str(ROOT / "lib" / "python"))
elif LIB_MODE != "installed":
    raise SystemExit("ADP_QUICKSTART_LIB must be 'vendored' (default) or 'installed'")

from adp import dealrecord, models, persistence, settlement, state_machine   # noqa: E402,F401  (the reference implementation, used unmodified)
from adp.canonical import object_hash                                    # noqa: E402,F401  SHA-256 over the RFC 8785 (JCS) canonical JSON
from adp.crypto import Keypair, sign_object, verify_object_signature     # noqa: E402,F401

if LIB_MODE == "installed":
    import adp
    assert ROOT not in Path(adp.__file__).resolve().parents, "installed mode but adp is imported from the quickstart folder"

EXCHANGE_FILES = ["00_authorization.json", "01_proposal.json", "02_agreement.json", "03_input.json", "04_delivery.json", "05_check_log.json",
                  "06_verification.json", "07_decision.json", "08_record.json"]


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=True) + "\n", encoding="utf-8")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def solve(task_input):
    """The task both agents agreed on: normalise invoice lines (sort by SKU) and total them. INTEGERS ONLY - ADP's canonical JSON rejects floats
    (use cents or strings for decimals)."""
    lines = sorted(task_input["lines"], key=lambda line: line["sku"])
    return {"lines": lines, "totalCents": sum(line["qty"] * line["unitCents"] for line in lines)}


TASK_INPUT = {"lines": [{"sku": "B-200", "qty": 3, "unitCents": 1250}, {"sku": "A-100", "qty": 2, "unitCents": 4999}, {"sku": "C-300", "qty": 1, "unitCents": 15000}]}
