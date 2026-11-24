# Activation Round-Trip Verification - 2026-11-24

## Scope

Use widget `/A` activation, not `/AA /U` mouse-up, for the existing
`enforceLimits(event.target);` script. No accepted ballot is modified.
This is demonstration viewer verification, not election certification.

## Observed Results

| Check | Result |
| --- | --- |
| Nutrient reopens exported Manila PDF | Pass: senator codes 002-013 persisted; 001 and 014 unchecked and disabled at limit |
| Repeated replacement | Pass: 10 cycles, 40 sequential UI clicks, without deliberate delays; no reopening between cycles |
| Accessibility after replacements | Pass at observed checkpoints: selected 002-013; unchecked alternatives disabled |
| Independent exported-field inspection | Pass: 269 mapped fields, appearances, selection limits, report and source hash agree |
| Export after replacement cycles | Same PDF SHA-256 as initial export; same final selection set |
| Acrobat opening | Pass: exported PDF opens and saved marks render |
| Acrobat mouse limits/replacement | Blocked: native coordinate interaction returned `noWindowsAvailable`; not a demonstrated PDF failure |
| Acrobat save/reopen | Not completed: Save As destination could not be safely confirmed; cancelled without writing |
| Acrobat print preview | Pass: two pages; selected printer A4 preview shrinks long ballot to 41%; no physical print submitted |

Rapid testing here means sequential automated clicks with no added delay, not
simultaneous input, touch-device testing, or a measured event-throughput guarantee.
The A4 preview is not proof of readable A4 output: a separate audit derivative
remains necessary. Acrobat Pro authoring capabilities were not evaluated.

## Evidence

Local evidence directory:
`/Users/rli/Documents/Codex/BDT-Activation-20261124-01/`

- Initial export: `verified-export/ballot.pdf` and `report.json`.
- Repeated-cycle export: `repeated-export/ballot.pdf` and `report.json`.
- Mapping: `MANILA-1ST-DISTRICT-39010001-mapping.json`.
- PDF SHA-256 (both exports): `7befe3046e1b0f27b2a6052d88a3aaee262314b253568eb3aa848a83747420df`.
- Mapping SHA-256: `3597b4b49a5edf525fecee36cb83b97bc601b8d6daa25c08c0b613eafbbd3e13`.

## Regression Gate

The renderer tests assert widget activation binding, absence of legacy mouse-up
binding, deterministic generation, and 100 cycles of scripted replacements.
These script tests supplement, not replace, viewer interaction checks.

Commands run in this slice:

- `node --test render-obt.test.mjs attach-reference-controls.test.mjs selection-repro.test.mjs`: 13 passed.
- Prototype `npm test`: 12 Node tests and 13 Vitest tests passed.
- `node scripts/inspect-export.mjs PDF MAPPING REPORT SOURCE_PDF`: verified 269 fields and matching selections.
- `git diff --check`: passed.

The PHP suite was not rerun; no PHP behavior changed in this focused commit.

## Commit Boundary

The renderer was previously untracked. The focused commit includes the renderer,
reference-control attachment, minimal reproduction, their tests, design JSON and
Node dependency lockfile. Other pending prototype, A4 and PHP work is excluded.

## Remaining

Complete Acrobat mouse selection/replacement and explicit save-as/reopen using a
new test copy. Verify the readable A4 derivative separately. No architectural
issues discovered during this slice.
