# SDK licensing policy · 2026-12-26 (supersedes the 21 December 2026 policy)

Private and noncommercial use, research, development and testing are free. Any commercial use is prohibited unless the rights holder has given prior express written approval.

## Existing grants (unchanged)
[SDK 0.1.0rc2](https://github.com/artavares79-hash/skelo-adp-developers/releases/tag/sdk-v0.1.0rc2) and the copies of reference modules, examples and documentation covered by its [MIT notice](../sdk/NOTICE.md) remain under the [MIT license](../sdk/LICENSE), including commercial software use, modification, redistribution and sale. The same applies to the files the [rights inventory](rights-inventory.md) lists as MIT. No release label, update, hosted-service term or this policy revokes these permissions.

## New SKELO-owned material
The agent-deal-protocol 0.1.2 packages (Python and TypeScript), quickstart, reference code, specification text, documentation, schemas, examples and tests are licensed under the [SKELO ADP Non-Commercial License 1.0](../LICENSE) (`LicenseRef-SKELO-NC-1.0`): free for private and noncommercial use, research, development and testing; any commercial use is prohibited unless the rights holder gave prior express written approval in text form. This is not an open-source license.

## Separation
Restricted material sits outside the MIT tree (`sdk/`). Each package states its license in its metadata and ships `LICENSE`, `NOTICE` and `LICENSES/`. The [per-file inventory](../legal/rights-inventory.json) and [`REUSE.toml`](../REUSE.toml) assign every file one license; byte-identical MIT files inside packages are named explicitly. No package is labeled with a blanket license that hides this split.

## Hosted service and approvals
Hosted use is governed by the separate [service terms](service-terms-v1.md). [Request approval](https://github.com/artavares79-hash/skelo-adp-developers/issues/new?template=integration-interest.yml) (no confidential information) or write to skelo@iamskelo.com; approval exists only when issued in writing by the rights holder.

## Registries
The packages are distributed through GitHub releases only. No PyPI or npm package is published by the project; third-party uploads under these names are not authorized by it.
