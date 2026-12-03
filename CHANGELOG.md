# Changelog

All notable agent config iterations, QLoRA pipeline milestones, and release tags for `gemma4-agent`.

## `[v2.1.0]` — 2026-12-03 — CI Automation, Cycle Guard & `--git-ref` Builder
- Refactored `scripts/build_submission.py` to deduplicate path traversal checks, enforce sub-agent cycle detection, check symlinks before directory pruning, and add `--git-ref <tag>` archive extraction (`build V13 / V8 / V21` directly from Git tags).
- Added `.github/workflows/ci.yml` verifying unit tests + submission packaging on Python `3.11` and `3.12`.
- Added cycle-detection & `--git-ref v0.13.0` tests and clarified historical banners on early V2 notes.

## `[v2.0.0]` — 2026-12-03 — Plug-and-Play Open-Source Release
- Reorganized repository into one canonical `submission/` package, portable CLI `scripts/`, 3 Kaggle `notebooks/`, `tests/`, `docs/`, and ADRs (`ADR-001`–`ADR-004`).
- Added `scripts/build_submission.py` enforcing the competition YAML/include/kebab-case/`<3 GiB` contract.
- Added offline contract & portability verification tests (`tests/`).
- Removed hardcoded local paths and Kaggle usernames across all scripts and notebooks.

## `[v1.4.0]` — 2026-12-02 — V22 Benchmark Notebook & Post-Mortem
- Added `notebooks/3_kaggle_benchmark_v22.ipynb` to evaluate V22 QLoRA adapters against the 15-task `DIAG_IDS` holdout.
- Recorded `V22 alpha8` at `3/15 (0.20)` in `86.3 min` vs `V21`'s `5/15 (0.33)` in `64.9 min` (ADR-002).

## `[v1.3.0]` — 2026-12-02 — 4x L4 QLoRA Training Stack
- Added `scripts/kaggle_train_qlora_4xl4.py` and `notebooks/2_kaggle_train_qlora_4xl4.ipynb`.
- Implemented Gemma 4 `O(L)` chunked SDPA attention + chunked MLP backward hooks, masked chunked cross-entropy (`MemorySafeTrainer`), canonical `2026-07-09` chat template preserving `<|channel>thought`, offline Hub-kernel bypass, preflight check (`13,864` tokens, `offload=False`), and live logging + NaN guard.

## `[v1.2.0]` — 2026-12-02 — Offline Wheel & Trace Bundler
- Added `scripts/build_offline_train_kit.py` to build a SHA256-verified Linux x86_64 cp312 wheelhouse and curated trace bundle for offline Kaggle L4 sessions.

## `[v1.1.0]` — 2026-12-01 — Frontier Teacher Trace ETL
- Added `scripts/build_teacher_traces.py` and `scripts/build_v2_frontier_traces.py` converting SWE-smith and frontier resolved trajectories into validated ATIF v1.7 traces with zero validation-repo leakage.

## `[v1.0.0]` — 2026-12-01 — Native Trajectory Collector
- Added `scripts/kaggle_collect_trajectories.py` and `notebooks/1_kaggle_collect_traces.ipynb` excluding the 15 `DIAG_IDS` holdout tasks.

## `[v0.21.0]` — 2026-12-01 — No-LoRA Speedup + Targeted Pytest Gate (Public `0.20` 🏆 / Private `0.12`)
- Removed zero-weight dummy `main_lora` (`enable_lora=False`) and periodic `get_status()` polling.
- Raised `max_tool_calls: 28 -> 30` and added explicit `PYTHONPATH=/workspace/src:/workspace python3 -m pytest` + anti-rationalization instructions.
- Achieved best local diagnostic (`5/15`, `64.9 min`) and highest Public score (`0.20`).

## `[v0.13.0]` — 2026-11-13 — Budget-Fit Single Agent (Public `0.17` / Private `0.18` 🏆 Best Overall)
- Switched to single clean `LlmAgent` (`90`-line `system.md`, `5,240B`) with kebab-case `skills/swe-patterns/SKILL.md` (`3,417B`), `temperature=0.2`, `calls=28`, `time=8m`, `output=8192`.
- Achieved highest combined cross-split performance (`0.175`: `0.17` Public, `0.18` Private).

## `[v0.8.0]` — 2026-11-01 — Time Budget & Analyzer Isolation (Public `0.12` / Private `0.18` 🏆)
- Increased `max_time_minutes: 4 -> 6` atop V4 (`code_analyzer` sub-agent + `max_output_tokens=16384` + `temp=0.1`).

## `[v0.0.0]` – `[v0.7.0]`, `[v0.9.0]` – `[v0.20.0]` — Iterative Single-Variable Ablations
- Full version-by-version tagged snapshots preserved chronologically in Git history and summarized in [`docs/experiment_log.md`](docs/experiment_log.md).
