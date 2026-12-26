# Rights and license inventory · 2026-12-26

Private and noncommercial use, research, development and testing are free. Any commercial use is prohibited unless the rights holder has given prior express written approval.  
Private und nichtkommerzielle Nutzung, Forschung, Entwicklung und Tests sind kostenlos. Jede gewerbliche Nutzung ist verboten, sofern der Rechteinhaber nicht vorab ausdrücklich schriftlich zugestimmt hat.

Machine-readable: [`legal/rights-inventory.json`](../legal/rights-inventory.json) (per file, with SHA-256), [`REUSE.toml`](../REUSE.toml), [`legal/terms.json`](../legal/terms.json). Licenses: [SKELO ADP Non-Commercial License 1.0](../LICENSE) ([DE](../LICENSE.de.md)), [MIT](../LICENSES/MIT.txt).

| Paths | License | Commercial use | Note |
|---|---|---|---|
| `sdk/**` | MIT | allowed under MIT | unchanged since the tag; includes copies of reference modules, examples, tests and docs |
| `packages/python/src/adp/canonical.py, packages/python/src/adp/crypto.py, quickstart/lib/python/adp/canonical.py …` | MIT | allowed under MIT | byte-identical to sdk/skelo_adp/core/canonical.py and crypto.py (SDK 0.1.0rc2) |
| `packages/python/**, packages/typescript/**, quickstart/** …` | LicenseRef-SKELO-NC-1.0 | prohibited unless prior express written approval | new SKELO-authored v0.1.2 packages; except the MIT files above |
| `reference/**` | LicenseRef-SKELO-NC-1.0 | prohibited unless prior express written approval | the five reference/adp primitives have byte-identical MIT-licensed copies under sdk/skelo_adp/core; those copies stay MIT |
| `spec/**, docs/**, conformance/** …` | LicenseRef-SKELO-NC-1.0 | prohibited unless prior express written approval | previously published without any license (reading only); this license grants noncommercial rights and does not withdraw any earlier-granted right |
| `(not published) backend, infrastructure, credentials` | proprietary | - | no license granted; access under docs/service-terms-v1.md |
| `cryptography (Python runtime dependency, not bundled)` | Apache-2.0 OR BSD-3-Clause | - | installed separately under its own license; no third-party source is bundled |
| `SKELO, SKELO ADP` | none | - | no trademark rights granted |

## What stays permitted commercially
* SDK 0.1.0rc2 (`sdk/`, tag `sdk-v0.1.0rc2` and its release archives) and the two files listed as MIT: commercial use, modification, redistribution and sale under the MIT notice terms. This cannot be withdrawn for copies already released.
* Third-party components under their own licenses.
* Anything the rights holder approves in writing (text form) for a named party, scope and term.
* Use that the law allows independently of copyright licensing is not changed by this inventory.

## What is not permitted without prior express written approval
Commercial use of everything assigned to `LicenseRef-SKELO-NC-1.0`, and of the hosted services (see [service terms](service-terms-v1.md)). Business evaluation, development or testing for business purposes counts as commercial use.

## Open points
* A trademark search and a legal review of these texts have not been done; the texts are not legal advice.
* Rights-holder identity is the project account; a legal entity does not yet exist.
