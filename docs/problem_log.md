# Problems Solved — Gemma 4 Developer Agent Competition

## V3 Prompt Fixes (Oct 15, 2026)

### Problem 1: Search Rabbit Holes (28 grep calls wasted in 200s)
- CAUSE: Agent had no hard limit on how many search calls to make
- FIX: Added "Hard cutoff" rule — max 3 search/grep/symbol-lookup calls, then commit to best file
- FILE: submission_v3/prompts/system.md (Step 1)

### Problem 2: Pattern Blindness (Agent used @model_validator when file used AfterValidator)
- CAUSE: Agent invented new patterns instead of copying existing ones from the file
- FIX: Added "Mirror existing idioms" rule — scan file for validation patterns, decorators, error message formats, use the same approach
- FILE: submission_v3/prompts/system.md (Step 2)

### Problem 3: Error Message Mismatch (pytest `match=` assertion failed)
- CAUSE: Agent raised ValueError with wrong message text; didn't check what test expected
- FIX: Added "Glance at tests" rule — optionally read test file to see expected error formats
- FILE: submission_v3/prompts/system.md (Step 2)

### Problem 4: /tmp Path Traversal Crash (write_file rejects /tmp paths)
- CAUSE: `write_file` tool only works inside `/workspace`, crashes with "Path traversal detected" for /tmp
- FIX: Added CRITICAL warning with heredoc workaround: use `run_command("cat <<'PYEOF' > /tmp/repro.py\n...\nPYEOF")`
- FILE: submission_v3/prompts/system.md (Scratch Files section)

### Problem 5: Blind Edit Retries
- CAUSE: Agent retried edit_file with same arguments after failure, wasting calls
- FIX: Added "Edit retry rule" — MUST call read_file before retrying any failed edit
- FILE: submission_v3/prompts/system.md (Step 3)

### Problem 6: No Rollback Mechanism
- CAUSE: If agent's edit caused test regression, it had no way to undo
- FIX: Added "Git rollback" rule — `git checkout -- path/to/file.py` to revert bad edits
- FILE: submission_v3/prompts/system.md (Step 3)

### Problem 7: Output Truncation in pytest
- CAUSE: pytest output could exceed 5000 char command truncation limit
- FIX: Changed pytest command to use `--tb=short` and `| head -40`
- FILE: submission_v3/prompts/system.md (Step 4)

### Problem 8: read_file Truncation
- CAUSE: Agent using 150-line windows would often hit 10000 char limit and lose content
- FIX: Changed guidance to recommend 50-70 line windows
- FILE: submission_v3/prompts/system.md (Environment section)

### Problem 9: Agent Dies With No Patch
- CAUSE: Agent exhausts tool calls exploring without ever editing
- FIX: Added "Emergency mode" — if remaining tool calls ≤ 3, immediately stop, edit, submit
- FILE: submission_v3/prompts/system.md (Budget Awareness)

### Problem 10: Sparse / Ultra-Short Issue Descriptions (56% in Rich, 30% overall)
- CAUSE: Issues containing only a title like "proxy isatty" and an offline GitHub URL caused agent to get lost
- FIX: Added "Sparse / Short Issue Rule" — ignore GitHub URL, extract core symbol/operation, grep 'def keyword' or search_similar_code directly
- FILE: submission_v3/prompts/system.md (Step 1)

### Problem 11: Thinking Budget Under-Allocation (V2 reduced thinking_budget to 2048)
- CAUSE: 2048 token thinking budget cut deep reasoning short on complex bugfixes (V1 scored 0.13 with 4096; V2 scored 0.12 with 2048)
- FIX: Reverted thinking_budget to 4096 in sampling.yaml per official HARNESS_README recommendations while enforcing prompt-level thinking discipline
- FILE: submission_v3/configs/sampling.yaml

## V3 POST-MORTEM: Score DROPPED to 0.08 (from V1's 0.13)

### Root Cause: TOO MANY RULES CONFUSED THE 4-BIT QUANTIZED MODEL
- V3 added ~18 lines of new rules to V1's 105-line prompt
- Small quantized models (31B-4bit) follow rules LESS reliably as instruction count grows
- Specific problems: Hard cutoff (3 calls max) too rigid, Emergency mode produces junk patches,
  Sparse issue rule mentions "Rich tasks" causing confusion, 50-70 line reads forces more calls
- LESSON: More rules = worse score. SIMPLICITY WINS.

## V4: Minimal Delta Experiment (Oct 19, 2026)

### Strategy: V1 + ONLY 2 surgical fixes, NOTHING ELSE
- Started from EXACT V1 copy (the 0.13 scorer)
- Adapters KEPT (V1 had them and scored 0.13, V2 removed them and scored 0.12)
- All configs IDENTICAL to V1 (thinking_budget 4096, temp 0.1, 4min/40calls)

### Fix 1: /tmp write_file crash prevention (1 line added, line 78)
- WHAT: Added CRITICAL warning that write_file crashes on /tmp paths, with heredoc workaround
- WHY: Confirmed crash in V2 notebook test (fastapi_15588)
- RISK: Minimal — just prevents a known crash, doesn't change behavior otherwise

### Fix 2: Error message style matching (1 line added, line 29)
- WHAT: "When adding error messages or exceptions, copy the exact wording style from similar messages already in that file."
- WHY: V2 fastapi_15588 task failed because agent used different error text than codebase convention
- RISK: Minimal — gentle guidance, not a hard constraint

### V4 Diff from V1: EXACTLY 2 lines added (107 vs 105 total)
### V4 Size: 175KB (same as V1 — adapters included)
### Git tag: v4-minimal

## V5: Thinking Budget Cap Experiment (Oct 25, 2026)

### Problem: Thinking Blowup Consuming All Time Budget
- CAUSE: On 5/15 diagnostic tasks, agent produced 8-10K char thinking turns (each ~110 seconds)
  consuming 75%+ of the 240s time budget, leaving no time for actual tool calls → "no patch"
- EVIDENCE: Solved tasks had thoughts under ~3100 chars. Failed "no patch" tasks had 2-3 
  thinking turns of 8-10K chars each, but only 2-7 tool calls total.
- FIX: Reduced thinking_budget from 4096 → 1024 tokens in sampling.yaml
- RATIONALE: 1024 tokens ≈ 4000 chars. Solved tasks used ~800 tokens (fits within 1024).
  The 2000-2500 token blowups will be capped, freeing time for tool calls.
- FILE: submission_v5/configs/sampling.yaml (line 5)
- RISK: Hard tasks might produce bad patches instead of no patches. But a bad patch 
  occasionally stumbles into correctness; no patch never does.
- SINGLE VARIABLE: This is the ONLY change from V4. No prompt changes. No config changes.
  Lesson from V3: one change at a time.

## V6 Score Drop: 0.13 → 0.10 (Nov 1, 2026)
PROBLEM: V6 (max_output_tokens 16384→8192) scored 0.10, WORSE than V4's 0.13.
CAUSE: Reducing max_output_tokens from 16384 to 8192 truncated the model's output on complex tasks. The crash fix for 1 task was outweighed by output truncation hurting 2+ other tasks.
FIX: REVERT. V8 keeps max_output_tokens at 16384 and instead changes max_time_minutes from 4→6.
LESSON: max_output_tokens 16384 is critical. Never reduce it.

## V8: Time Budget Increase (Nov 1, 2026)
CHANGE: max_time_minutes: 4 → 6 in eval_config.yaml
RATIONALE: Kaggle forums confirm 0.24 teams use 8+ min per task. Our 4-min cap caused 8-9 tasks to timeout. 6 min is safe (120×6=12hrs fits 12hr limit).
STATUS: Ready to submit

## Key Forum Findings (Nov 1, 2026)
1. 0.24 score = prompt-only ceiling (no LoRA needed)
2. 0.24 baseline config: max_time_minutes=8, timeout_seconds=240, temp=0.2
3. reasoning_content bug: vLLM drops thinking between tool calls (reasoning_content vs reasoning key mismatch)
4. This bug causes agent to forget plan, loop, re-derive logic = massive time waste

## V8 Score Drop: 0.13 → 0.12 (Nov 7, 2026)
PROBLEM: V8 (max_time_minutes 4→6) scored 0.12, slightly worse than V4's 0.13.
CAUSE: More time = agent loops longer without productive edits. Agent's problem isn't time, it's getting stuck in exploration loops.
LESSON: Time increase alone doesn't help. The agent needs to be MORE EFFICIENT, not have more time.

## CRITICAL DISCOVERY: Sub-Agent Is The Problem (Nov 7, 2026)
FINDING: Kaggle forums confirm that multi-agent setups (our code_analyzer agent_tool) HURT scores.
EVIDENCE:
  - Sub-agents cause "continuation nudge resets" (agent restarts from stage 1)
  - Context duplication when sub-agent output floods main agent's context
  - Premature compaction deletes critical bug info
  - 0.24 baseline = SINGLE agent, NO sub-agents
FIX: V9 removes code_analyzer agent_tool from agent.yaml (3 lines removed)
EXPECTED: Score should improve since single agent avoids all sub-agent overhead


## V9 Score: 0.12 (Nov 8, 2026) — Sub-Agent Removal HURT
PROBLEM: V9 (removed code_analyzer sub-agent) scored 0.12, same/worse than V4's 0.13.
CAUSE: HARNESS_README Section 10 explicitly recommends AgentTool with skip_summarization:true
for context window isolation. Without it, all read_file outputs flood main agent context →
faster context compaction → agent forgets what files it read.
LESSON: Keep the sub-agent. Context isolation matters more than avoiding sub-agent overhead.
AUDITOR NOTE: 0.13 vs 0.12 difference may be statistical noise (SD ≈ 0.04 for ~60 tasks).
All config changes V5-V9 may be noise rather than real effects.

## V10: Eval Config Alignment (Nov 8, 2026)
CHANGE: Based on V4 (our best). Two eval_config changes:
  - timeout_seconds: 120 → 240 (each command gets 4 min instead of 2 min)
  - max_tool_calls: 40 → 28 (force decisive behavior, earlier budget_warning)
RATIONALE:
  - HARNESS_README: default command timeout is 300s. Our 120s was too restrictive for pytest.
  - Budget warning fires when remaining_tool_calls ≤ 10. With max=40: warning at call 30.
    With max=28: warning at call 18 → agent submits much sooner instead of looping.
  - V8 failed because more time + same 40 calls = agent loops longer.
    V10's logic: fewer calls = agent CAN'T loop + more timeout per call = tests complete.
  - Everything else identical to V4: prompt, sampling, agent.yaml (WITH sub-agent), adapters.
RISK: Low. Worst case = same noise band as V4-V9. No prompt changes (V3 lesson).

=== V11 (Nov 8, 2026) ===
Problem: V4-V10 all config changes scored equal or worse than V4 (0.13). Root cause analysis of V10 diagnostic logs showed 33% of failures are "right file, wrong fix" (reasoning error), 27% are thinking blowups (90-250s per turn), and the rest are no-patch/timeout situations.
Fix: V11 = V4 + prompt-only change. THREE surgical additions to system.md:
  1. "Step 2.5: Verify Your Theory" — agent must verify fix logic before editing (targets wrong-fix failures)
  2. "Thinking Discipline" — cap reasoning blocks, stop re-analyzing, try different approach after 3 files (targets thinking blowup)
  3. "Emergency Edit Rule" — force edit after 25+ tool calls or 3+ minutes without editing (targets no-patch)
  Everything else IDENTICAL to V4: eval_config (120s timeout, 40 calls, 4min), sampling (temp 0.1, thinking 4096, output 16384), adapters, sub-agent.
Status: Built. submission_v11.zip ready for leaderboard. kaggle_dataset_v11.zip ready for notebook diagnostic.

=== V12 (Nov 11, 2026) ===
Problem: V4-V11 all score 0.13 on leaderboard. Prompt engineering hit ceiling (V11 diagnostic proved model ignores new instructions). Config tweaks are all noise. 0% FastAPI solve rate. Skills directory never used despite harness support.
Fix: V12 = V4 + ONE addition: skills/swe_patterns/SKILL.md. Contains repo-specific file maps and fix patterns.
  agent.yaml: added `skills: [skills/swe_patterns]`
  SKILL.md content: FastAPI file map (dependencies/utils.py = 40% of patches, key functions: analyze_param 15x, get_dependant 12x), Rich file map, Requests file map, fix guidelines.
  Everything else IDENTICAL to V4: eval_config (120s, 40 calls, 4min, 80 turns), sampling (temp 0.1, thinking 4096, output 16384), system.md (V4 original), adapters, sub-agent.
  Key insight: Skills use Progressive Disclosure — only frontmatter loaded at startup, body injected on demand. Won't bloat context for non-matching repos.
Status: Built. submission_v12.zip (leaderboard), kaggle_dataset_v12.zip (notebook diagnostic).


## V13 Budget-Fit Build (Nov 13, 2026)

### Problems Identified:
1. V11 scored 0.06 — root cause: behavioral instructions (emergency edit, thinking cap) not context bloat
2. SequentialAgent/LoopAgent causes 0.06-0.08 due to swegemma harness bugs (nudge restarts from Stage 1)
3. Compaction bug: LlmEventSummarizer ignores function_call/function_response, wiping tool history
4. Our max_time_minutes=4 is HALF of what 0.24 teams use (8 min)
5. Our max_tool_calls=40 encourages aimless exploration; 0.24 teams use 28 (forces discipline)
6. Our max_output_tokens=16384 leaves only 16K input tokens; 8192 gives 24K input tokens
7. Our temperature=0.1 is too deterministic; 0.24 baseline uses 0.2

### Fixes Applied:
1. Budget-Fit prompt rewrite — 3-phase workflow (25% shorter than V4)
2. Removed sub-agent (single agent matches 0.24 approach)
3. max_time_minutes: 4 → 8
4. max_tool_calls: 40 → 28
5. max_output_tokens: 16384 → 8192
6. temperature: 0.1 → 0.2
7. Added skills/swe_patterns for repo domain knowledge
8. Added AST syntax check after every edit
9. Added git diff/status pre-submit check


## V12 CATASTROPHE: SKILL.md Name Mismatch (Nov 14, 2026)
PROBLEM: V12 scored 0.00 on leaderboard. ALL 15/15 notebook diagnostic tasks also failed.
ROOT CAUSE: SKILL.md frontmatter had `name: swe-fix-patterns` (hyphens) but directory was `skills/swe_patterns` (underscores). ADK requires EXACT match.
ERROR: ValueError: Skill name 'swe-fix-patterns' does not match directory name 'swe_patterns' → SubmissionValidationError on EVERY task.
FIX: Changed SKILL.md `name` field from `swe-fix-patterns` to `swe_patterns`.
FIXED IN: V12 and V13 SKILL.md files. Both zips rebuilt.
LESSON: ADK skill `name` in YAML frontmatter MUST use underscores matching the directory name. NEVER use hyphens.
NOTE: This same bug existed in V13 — fixed before submission.

## V13 SKILL.md Name Bug Round 2 (Nov 14, 2026)
PROBLEM: After fixing underscores to match directory, `name: swe_patterns` STILL failed.
ROOT CAUSE: ADK Frontmatter validator enforces **kebab-case** (a-z, 0-9, hyphens ONLY). Underscores are INVALID.
ERROR: `Value error, name must be lowercase kebab-case (a-z, 0-9, hyphens), with no leading, trailing, or consecutive delimiters`
FIX: THREE changes needed:
  1. Directory renamed: `skills/swe_patterns` → `skills/swe-patterns`
  2. SKILL.md name changed: `swe_patterns` → `swe-patterns`
  3. agent.yaml reference changed: `skills/swe_patterns` → `skills/swe-patterns`
LESSON: ADK skill naming rule = **kebab-case everywhere** (directory + name field). NO underscores, NO uppercase.
  - VALID: `swe-patterns`, `fix-tools`, `my-skill-v2`
  - INVALID: `swe_patterns` (underscores), `SwePatterns` (uppercase), `swe--patterns` (consecutive hyphens)


## V14: Test-First + No Adapter (Nov 15, 2026)

### Problems Identified (from V13 diagnostic 3/15):
1. 6/15 tasks = "right file, wrong fix" (40% of failures) — agent finds correct file but makes wrong edit
2. fastapi_14479: error message off by 1 word ("Query param" vs "Query parameter") — test file has the expected wording
3. fastapi_14303: fix 99% identical to official — running pytest would have caught the tiny difference
4. Both tasks finished FAST (86s, 110s) with 2+ minutes remaining — had time to iterate
5. LoRA adapter (main_lora) may be adding noise on quantized model per forum consensus

### Fixes Applied:
1. **Test-First Workflow** — Added "Step A: Read test file BEFORE editing" to Phase 2 of system.md.
   Agent must find and read relevant test function to understand expected error messages, return
   values, and assertions BEFORE writing any fix. This targets the 40% "right file wrong fix" failures.
2. **Adapter Removed** — Removed `adapter: main_lora` from agent.yaml and adapter files from zip.
   Forum consensus: clean prompt engineering > LoRA on quantized gemma-4-31b-it-qat-w4a16-ct.
3. **Prompt Trimmed** — Removed redundant sections: duplicate "find test" line (now in Step A),
   "sanity check" fallback, minor text compression. Size: 4,940 bytes (V13 was 5,240 = 6% smaller).

### What STAYED THE SAME (don't change what works):
- eval_config: timeout=120s, calls=28, time=8min, turns=80
- sampling: temp=0.2, top_p=0.95, output=8192, thinking=4096
- skills/swe-patterns/SKILL.md (repo file maps)
- Single LlmAgent, no sub-agent

### Files:
- submission_v14.zip: 5 files, 5.9KB (no adapter files)
- kaggle_dataset_v14.zip: 6 files, 6.1KB (with dataset-metadata.json)

## V15 Build (Nov 17, 2026)

### Problem 15: Tool Call Budget Too Tight (28 calls)
- CAUSE: V13 used max_tool_calls=28. Tasks like rich_4075 exhausted all 28 calls with ZERO patch. requests_7502 used 26/28, no room for scope verification.
- FIX: Increased max_tool_calls from 28 to 35. Forum consensus: 30-40 is optimal sweet spot.
- FILE: submission_v15/eval_config.yaml

### Problem 16: Command Timeout Too Short (120s)
- CAUSE: V13 used timeout_seconds=120. Heavy pytest runs on FastAPI/Rich repos can false-timeout at 120s.
- FIX: Increased timeout_seconds from 120 to 240. Forum proven: 120-240s range recommended, 240 prevents false positives.
- FILE: submission_v15/eval_config.yaml

### Problem 17: Error Message Wording Mismatch
- CAUSE: Agent writes "Query param" instead of "Query parameter" (fastapi_14479). Doesn't check nearby code for existing wording patterns.
- FIX: Changed prompt to explicitly instruct: "grep the same file for similar messages first" with example command.
- FILE: submission_v15/prompts/system.md (Phase 2, Step 1)

### Problem 18: Agent Loops on Same Tool Call
- CAUSE: Agent repeats same grep/read_file with identical args when stuck, wasting budget.
- FIX: Added anti-loop line: "If a tool call fails or returns the same result, do NOT repeat it — try a different approach."
- FILE: submission_v15/prompts/system.md (Phase 2, Step 1)

### Problem 19: V15 Notebook Timeout on Kaggle (Nov 18, 2026)
- CAUSE: Changed timeout_seconds from 120 to 240. With ~129 tasks, each task could run individual commands for up to 240s (vs 120s), making many tasks hit the 8-minute max_time_minutes cap. Total: 129 × 5+ min avg = ~11+ hours → exceeded 12-hour competition limit.
- FIX: Reverted timeout_seconds back to 120 (matching V13). Kept max_tool_calls=35 and prompt changes (the actual improvements). The 5/15 diagnostic wins came from extra tool calls, not from longer command timeouts.
- FILE: submission_v15/eval_config.yaml
- LESSON: NEVER increase timeout_seconds. It makes EVERY task potentially slower, multiplied by 129 tasks = notebook timeout. The per-command timeout is a safety valve that HELPS by killing hung commands faster.


## V16 Build (Nov 18, 2026)
- Built V16 based on deep analysis of V15 diagnostic + competition forum intel
- Key finding: Top teams (E9 baseline, 0.24+) use max_tool_calls=50, not 28 or 35
- Forum data: Dropping from 50→25 calls loses 14 tasks
- V15 diagnostic: 3/10 failed tasks had commands that hung at timeout, wasting time
- V16 changes from V13: timeout_seconds 120→90, max_tool_calls 28→50, +2 prompt lines, timeout ref update
- V15 original TIMED OUT (timeout_seconds=240), V15b resubmitted with timeout=120
- Files: submission_v16.zip (179KB), kaggle_dataset_v16.zip (179KB)


## V17 Build (Nov 18, 2026)
- V17 = V16 + temperature 0.2 → 0.4
- Forum evidence: temp 0.4 solves 51/129 vs 0.2 solves 48/129 (+3 tasks)
- Higher temp helps model break out of repetitive loops during multi-turn code edits
- temp 0.4 and 1.0 are tied as top performers in community sweeps
- Files: submission_v17.zip (179KB), kaggle_dataset_v17.zip (179KB)


## V15b Notebook Timeout Fix (Nov 19, 2026)
- V15b (timeout=120, calls=35, time=8) ALSO got Notebook Timeout!
- ROOT CAUSE: max_tool_calls=35 (not just timeout_seconds=240)
- 7 extra calls × 15s avg × 45 tasks = +79 min → pushes over 12 hours
- CRITICAL RULE: More calls REQUIRES less max_time_minutes to compensate!
- FIX: max_time_minutes 8 → 6 in V16 and V17
- Also: max_tool_calls 50 → 35 (50 is too aggressive with time=6)
- V16: timeout=90, calls=35, time=6, temp=0.2
- V17: timeout=90, calls=35, time=6, temp=0.4
- NEVER increase calls without reducing time! This is now a hard rule.


## V17 Regression Fix → V18 (Nov 20, 2026)

### Problem: V17 scored 0.13 (DOWN from V13's 0.17)
- CAUSE: 5 simultaneous changes from V13 (timeout 120→90, calls 28→35, time 8→6, temp 0.2→0.4, +2 prompt lines)
- PRIMARY CULPRIT: max_time_minutes=6 killed tasks that needed 5-8 minutes (rich_4075 died at 6:00, was solved at 5.3min in V15)
- SECONDARY: Too many changes at once → impossible to isolate what helped/hurt
- FIX: V18 = V13 EXACT COPY + ONLY temperature 0.2→0.4 (single-variable test)
- FILE: submission_v18/configs/sampling.yaml (temperature: 0.2 → 0.4)
- EVIDENCE: V13 proven at 0.17. Forum data says temp=0.4 gives +3 tasks on 129-task eval.


## V18 Result + V19 Build (Nov 25, 2026)

### V18 Result: 0.17 (temperature neutral)
- CAUSE: Temperature 0.2 vs 0.4 makes no difference on leaderboard
- CONCLUSION: Forum sweep data (+3 tasks at 0.4) = noise/doesn't translate to public eval
- Both V13 (0.2) and V18 (0.4) = 0.17

### V19: Enhanced SKILL.md
- CHANGE: Added 563 bytes of failure-specific patterns to SKILL.md
- Targets "right file, wrong fix" failures (6/15 diagnostic tasks)
- Added: FastAPI exact wording ("Query parameter"), Rich regex rules, Requests single-function fix
- FILE: submission_v19/skills/swe-patterns/SKILL.md
- EVIDENCE: Skills use progressive disclosure (no prompt bloat). V12 naming bug (0.00) was the ONLY skill failure — content was fine.

### Key Finding: 0.17-0.18 is prompt-only ceiling
- Forum consensus: LoRA fine-tuning needed for 0.20+
- Our adapter (rank=4, layer 0 only, 213KB) = placeholder
- Real adapters: rank=16-32, layers 30-59, 50-200MB


## V20 Change — Forum "Winning Standard" Sampling (Nov 29, 2026)

### Problem: Overly Deterministic Sampling (temp=0.2)
- CAUSE: Our temperature=0.2 makes the model pick the most probable token every time, resulting in narrow/repetitive reasoning paths. Forum research revealed top competitors (0.20-0.24 scores) use temperature=1.0 with top_k=64 as the "winning standard" for thinking-mode Gemma 4.
- FIX: Changed sampling.yaml: temperature 0.2→1.0, added top_k=64. Everything else identical to V13.
- FILE: submission_v20/configs/sampling.yaml
- RATIONALE: With thinking mode ON (thinking_budget=4096), temp=1.0 gives model stochastic freedom to explore diverse reasoning paths in thinking tokens, then act decisively. top_k=64 constrains to top-64 candidates for controlled diversity.


## V21 — Zero-Overhead Speedup + Pytest Gate Fix (Dec 1, 2026)

### Root Causes Found in V19/V20 Diagnostic Logs
1. Dummy `main_lora` adapter had `lora_B.weight` = 100% zeros (zero learning), yet `enable_lora=True` in vLLM added ~15-20% decode latency overhead (`V14` failed at 0.15 only because prompt also changed to Test-First Step A).
2. `Call get_status() after every 3-4 tool calls` in `system.md` burned extra LLM thinking turns (called even after Call #1 on `rich_3506`), whereas `swegemma` already auto-injects `budget_warning` when `<=10` calls remain.
3. 5+ "right file, wrong fix" failures (`fastapi_14430`, `14361`, `14303`, `rich_3506`, `rich_3278`) ran `pytest` **0 times**, and `requests_7309` saw `pytest` return `....F` and dismissed it as "existing tests expect buggy behavior".

### Fix Applied (`submission_v21` / `kaggle_dataset_v21`)
- Removed `adapter: main_lora` from `agent.yaml` and omitted `adapters/` (`enable_lora=False` in vLLM).
- Set `max_tool_calls: 30` in `eval_config.yaml` (safe bound inside 12h eval once LoRA slowdown & `get_status()` polling removed).
- Removed `get_status()` polling rule and added targeted `pytest` (`PYTHONPATH=/workspace/src:/workspace python3 -m pytest ...`) + anti-rationalization rule in `prompts/system.md` (`5,672` bytes).
- Built Wave 2 `4x L4` pipeline: `scripts/kaggle_collect_trajectories.py` (excludes 15 `DIAG_IDS`, collects native resolved `trace_*.json` from 81 fast+medium train-fold tasks) and `scripts/kaggle_train_qlora_4xl4.py` (4-bit NF4 QLoRA on `unsloth/gemma-4-31B-it` across 4x L4, targeting only `language_model` projections, exporting verified `alpha=8` and `alpha=16` adapters).

- V21 15-task notebook diagnostic PASSED with **5/15 (0.33)** in 3,896s total (faster than V19's 3,906s despite calls=30; unlocked `fastapi_14616` + 4x speedup on `rich_3067`). Ready to submit `submission_v21.zip` for Dec 1 UTC slot while running Wave 2 notebooks (`notebooks/1_kaggle_collect_traces.ipynb` -> `notebooks/2_kaggle_train_qlora_4xl4.ipynb`) for Dec 2 LoRA `V22`.
