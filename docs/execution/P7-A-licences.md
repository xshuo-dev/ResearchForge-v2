# Task A — the nine components that shipped no licence text

Status: **resolved**, `missingLicenceText = 0`, verified end to end by
`scripts/p7_licence_gate.py` → `evidence/p7_licences.json` (10/10 checks true,
`sha16 f684074c753bd69a`, distribution archive `69e1e442685bf9a0`).

No licence file was edited. Every byte below was copied out of an upstream artifact, an
upstream tagged source tree, or the SPDX licence list; `third_party/licences/<name>/PROVENANCE.json`
records which, plus the sha256 of both the archive and each extracted text.

## The nine components

| Component | Version | Licence (declared) | Where the text came from | Bundle |
|---|---|---|---|---|
| browser-use-sdk | 3.12.1 | MIT (`License-Expression`) | SPDX canonical MIT text — upstream publishes none | `MIT.TXT` 1078 B `b05785f9f18e6716` |
| fastmcp-slim | 3.4.11 | Apache-2.0 | `PrefectHQ/fastmcp` at tag `v3.4.11` | `LICENSE` 11356 B `43070e2d4e532684` |
| func_timeout | 4.3.5 | LGPL-2.0-only (classifier) | PyPI sdist `func_timeout-4.3.5.tar.gz` | `LICENSE` 7651 B `da7eabb7bafdf7d3` |
| openhands-sdk | 1.60.1 | MIT | `OpenHands/software-agent-sdk` at tag `v1.60.1` | `LICENSE` 1079 B `14a9b631c658eee6` |
| openhands-tools | 1.60.1 | MIT | same repository and tag | `LICENSE` 1079 B `14a9b631c658eee6` |
| opentelemetry-semantic-conventions-ai | 0.4.13 | Apache-2.0 | `traceloop/openllmetry` **branch** `main` | `LICENSE` 11357 B `c71d239df91726fc` |
| sqlite-vec | 0.1.9 | MIT OR Apache-2.0 | `asg017/sqlite-vec` at tag `v0.1.9` | `LICENSE-APACHE` 10931 B `a38070a94d4afd9c`, `LICENSE-MIT` 1068 B `6ce72bbe12d975bd` |
| tokenizers | 0.23.3 | Apache-2.0 | PyPI sdist `tokenizers-0.23.3.tar.gz` | `LICENSE` 11357 B `c71d239df91726fc` |
| tom-swe | 1.0.3 | MIT (classifier) | SPDX canonical MIT text — upstream publishes none | `MIT.TXT` 1078 B `b05785f9f18e6716` |

Full provenance, archive sha256 values and the per-file record live in
`third_party/licences/INDEX.json` and each component's `PROVENANCE.json`.

## Three things a reviewer must see

1. **`func_timeout` 4.3.5 is inconsistent upstream.** Its metadata says `License: LGPLv2` and
   the classifier says LGPLv2, but the LICENSE file inside its own sdist is the **LGPL
   version 3** text (7651 B). The file is shipped verbatim; the mismatch is reported, not
   corrected. LGPL obligations therefore apply as written: the licence text travels with
   the binary, and the component stays a separate, replaceable Python package rather than
   being statically compiled into the product.
2. **`browser-use-sdk` and `tom-swe` publish no licence file at all** — not in the wheel, not
   in the sdist, not in the tagged source tree (`browser-use/sdk` has no `LICENSE`; the
   `All-Hands-AI/ToM-SWE` repository is archived and has none). Their MIT assertion exists
   only in package metadata. The bundled text is the SPDX canonical MIT text, whose copyright
   line reads `<year> <copyright holders>`: **the rights holder has to confirm that line
   before the package is distributed.** This is the one item in Task A that cannot be closed
   by engineering — marked HUMAN REVIEW REQUIRED.
3. **`opentelemetry-semantic-conventions-ai` 0.4.13 has no release tag** in its monorepo, so
   its Apache-2.0 text comes from branch `main`. The text was byte-identical to the Apache-2.0
   text in `tokenizers` and `fastmcp-slim`, but the provenance says "branch" so nobody later
   mistakes it for a versioned artifact.

No component in the payload publishes a `NOTICE` file, so no NOTICE aggregation was needed;
the generated `licences/THIRD-PARTY-NOTICES.txt` says so per component.

## How it is shipped and verified

- `apps/desktop/scripts/p7_installer.py::stage()` copies `third_party/licences/**` into
  `licences/third-party/<component>/` and writes `licences/THIRD-PARTY-NOTICES.txt`.
- `package()` assembles `dist/ResearchForge-0.1.0-win-x64/` plus a zip; the receipt records
  file count, archive sha256 and the setup program sha256.
- `scripts/p7_licence_gate.py` then performs a **real silent install** into a scratch folder
  and asserts: install exit 0, all nine components' texts present, notices present, SBOM
  present, and every installed text byte-identical to the curated copy.
- `tests/test_licence_notices.py` (22 cases) keeps the invariants in the normal test run:
  provenance present, texts unedited, texts really are the licences they claim, the two
  upstream discrepancies stay recorded, SBOM has no component without text, and the staged
  payload carries every text.

## Still open (not engineering)

- HUMAN REVIEW REQUIRED: copyright holder line for `browser-use-sdk` and `tom-swe`.
- HUMAN REVIEW REQUIRED: whether shipping `func_timeout` under LGPL v3 is acceptable for the
  planned distribution model (source availability for that one package must be offered).
- The setup program itself is **not code-signed**; see `docs/execution/P7-E-signing.md`.
