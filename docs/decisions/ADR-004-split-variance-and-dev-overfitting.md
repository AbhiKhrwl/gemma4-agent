# ADR-004: Small-Split Shake-Up (`r = 0.090`) & Diagnostic Set Overfitting

## Status
Retrospective Finding (Post-Competition Public + Private Leaderboard Audit)

## Context
Across 15 valid scored competition submissions (`V1–V21`, excluding broken-skill `V12`), we observed:
- **Public Score Mean**: `0.132` (peak **`0.20`** in `V21`, `0.17` in `V13`/`V18`/`V19`)
- **Private Score Mean**: `0.119` (peak **`0.18`** in `V8` and `V13`)
- **Public-vs-Private Pearson Correlation**: **`r = 0.090`**

Pairwise single-variable changes showed massive variance across `~60`-task binary splits ($\sigma \approx \sqrt{0.13 \times 0.87 / 60} \approx 0.043$):
- `V4 -> V8` (`max_time_minutes: 4 -> 6` only): Public `0.13 -> 0.12`, Private `0.10 -> 0.18`
- `V13 -> V18` (`temperature: 0.2 -> 0.4` only): Public `0.17 == 0.17`, Private `0.18 -> 0.13`
- `V13 -> V19` (`+563B` rules targeting dev bugs in `SKILL.md`): Public `0.17 == 0.17`, Private `0.18 -> 0.13`
- `V13 -> V21` (`No-LoRA`, `calls=30`, explicit `pytest` gate): Public `0.17 -> 0.20`, Private `0.18 -> 0.12`

## Decision (Lessons for Future Agent Competitions)
1. **Separate Failure Analysis from Validation**: Never optimize prompts/skills solely against a single `15`-task dev subset (`DIAG_IDS`) and evaluate on those same `15` tasks — keep a strict untouched `30–40`-task local holdout split.
2. **Occam's Razor Portfolio Selection (`2/2` Manual Picks)**: Always manually select both final Kaggle slots — Pair #1 = highest Public/CV (`V21`), Pair #2 = simplest, least-overfitted generalist architecture among tied top scorers (`V13`, Combined Mean `0.175`, rather than heuristic-heavy `V19` or trusting auto-select).
