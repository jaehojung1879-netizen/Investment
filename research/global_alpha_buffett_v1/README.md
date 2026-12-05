# Global Alpha & Buffett Research Program v1

Independent of the Long-Horizon Alpha Atlas (read-only reference, commit `cbf60952`). Start with [REPORT-ko.md](REPORT-ko.md).

| Path | Content | Outcome read? |
|---|---|---|
| `sources/` | manifest of 399 captured files (SHA-256, vintage, rights) + E2 addendum (JKP Korea market), table coverage, eligibility, JKP return-basis evidence | metadata only |
| `theory/` | 15-family hypothesis and counter-evidence map; OSAP publication timeline | published facts only |
| `buffett/` | Berkshire published annual performance; Frazzini-Kabiller-Pedersen published tables | published, not recomputed |
| `mapping/` | Investment <-> external factor map by definition (28 rows) | none |
| `prereg/` | executable specs E1 v2, E1B, E2, E4 v2 (v1 specs kept, superseded); synthetic null calibration; MDE table | none |
| `approval/` | approval packets (`historical_execution_authorized: false`); structure-only input preflights | none |
| `code/` | capture, spec builders, readers, gate, gated runners | runners refuse without owner authorization |

## Gated studies (none authorized)

| Study | Spec | Runner | Registered tests (primary / all) |
|---|---|---|---|
| E1 US VW decile legs, 14 | `prereg/horizon-structure-v2.json` | `run_e1_horizon.py --execute --study E1` | MEAN 14 + VR 42 / 280 |
| E1B US large-cap legs, 13 | `prereg/horizon-structure-largecap-v1.json` | `run_e1_horizon.py --execute --study E1B` | MEAN 13 + VR 39 / 260 |
| E2 Korea JKP tercile legs, 14 | `prereg/korea-jkp-horizon-v1.json` | `run_e2_jkp.py --execute --study E2` | MEAN 14 + VR 42 / 224 |
| E4 Berkshire annual factor regression | `prereg/buffett-annual-v2.json` | `run_e4_buffett.py --execute --study E4` | 3 / 23 |

Execution path (each study independently, from the repository root):

1. Place the exact pinned input files in the study's `inputDir` (gitignored); `code/fetch_sources.py OUT` re-captures them.
   A digest mismatch is a new vendor vintage: write a new spec version, never edit a pinned digest.
2. `python -I research/global_alpha_buffett_v1/code/preflight_inputs.py --study <KEY> <dir>` must print `OK`
   (tables, columns, months, sentinels, validity runs; no return leaves the parser).
3. Independent review of the spec and code at a commit (request: `approval/final-review-request-v1.md`); on a separate
   execution branch per study, cut from that commit, the owner commits `approval/authorization-<key>.json` from the
   packet's `authorizationTemplate` as the ONLY change. Studies never share an execution branch.
4. Run the packet's exact command. `code/exec_gate.py` refuses any other argv, cwd, code, spec, input, environment,
   history, remote, existing result or existing lock; then it pushes the study lock tag absent-only BEFORE parsing
   any input. Any failure after that consumes the study.

Raw vendor files are never committed (rights). Synthetic checks: `<runner> --synthetic <scratch dir>`.
Tests: `tests/test_global_alpha_buffett_v1.py` (synthetic only; includes a throwaway git repository with a bare origin).
