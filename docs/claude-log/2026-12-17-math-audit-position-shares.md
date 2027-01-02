## 2026-12-17 - JEG-2001 math audit check 1: DDF position shares vs each chart's own split

Contract: read-only research for JEG-2001 (part of JEG-1575, gap G3 of the
JEG-1997 inventory). Compare DDF Value's QB/RB/WR/TE shares with each
published chart's own split at every league setting, flag departures from the
chart range and explain each from `docs/methodology.md`. No app code, config,
fixture or value changed. Cloud session, T1.

Deliverables:
- `docs/research/math-audit-position-shares.md` (generated)
- `tools/math_audit_position_shares.py` (regenerates it)

Numbers are research on pinned data (`data/fixtures/current/`, as of
2026-12-17, content week 15), not quotable copy (AGENTS.md, Accurate values
rule 5).

### Verified (check named)
- The Python reference reproduces the engine's live DDF weights at all 24
  1QB and superflex settings to 2.2e-16 (`tools/engine_dump.py` on the
  freshly built `dist/`, compared by `--engine-dump`).
  `fixedPieIndexed` and the Indexed order check are true at all 24.
- Live DDF Value prices one chart, FantasyCalc, at all 36 settings. USA Today
  and FantasyPros (Week 12) and CBS (Week 13) are left out as "not yet
  published for Week 15" (engine `excluded`, and `Setting.state()`).
- 109 departures in 35 of 36 settings; 0 unexplained. 20 are replacement
  level (E1): outside the native range, inside the above-waiver range.
  89 are the chart-sigma fallback (E2). The check: the live included set
  re-run with the four-chart sigma lands inside the range, at exactly 0.00 pp
  for every E2 cell.
- The single-chart shift is the sigma alone. At PPR/12/1QB, FantasyCalc's split
  with the four-chart sigma equals its split in the four-chart run to 0.01 pp.
  Live sigma is 0.2 at every position (ES-15.3 empty band); the four charts
  give 0.38–0.76 there. FantasyCalc estimates the same 15 players in both
  runs, so fill-in peers are not the cause.
- The script is deterministic: two runs give byte-identical docs.

### Claimed, not confirmed
- That the 0.2 fallback is uncalibrated rests on the code and ES-15.3 text.
  I found no calibration note; I did not search Linear history for one.
- The four-chart counterfactual prices the lagging charts on their Week 12–13
  lists. It is a comparison device, not what the page would show if they
  published Week 15.
- Not checked on the live site. This is a read-only research PR.

### Environment notes
- `make sync` (python3.12) rebuilt `dist/` for the engine dump. The rebuilt
  tracked files were restored with `git checkout --` before commit; none are
  in this PR.
- Python Playwright is not installed in the cloud image. A scratch venv with
  `pip install playwright` and `CHROMIUM_PATH` set to the preinstalled
  headless shell ran `tools/engine_dump.py`.
