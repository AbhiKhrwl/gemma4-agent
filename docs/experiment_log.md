# Experiment Log — Gemma 4 Developer Agent Competition

| Version | What Changed | Public Score | Run Duration | Date |
|---------|-------------|-------------|-------------|------|
| Baseline | data/sample_submission, untouched (1 min, 10 calls, temp 0.2, thinking 4096, dummy adapters) | 0.05 | unknown | Oct 12, 2026 |
| V1 | eval_config 4 min / 40 calls / 80 turns / timeout 120s, temp 0.1, thinking 4096, rewritten system.md + analyzer.md, adapters kept | 0.13 | unknown | Oct 12, 2026 |
| V2 | Adapters removed, thinking_budget 4096→2048, added 2 prompt rules (short thinking + early edit) | 0.12 | unknown | Oct 14, 2026 |
| V3 | Prompt + Config: search cutoff (3 calls), idiom mirroring, /tmp heredoc guard, edit retry rule, git rollback, emergency mode, pytest --tb=short, read_file 50-70 lines, sparse issue handling, thinking_budget reverted to 4096 | 0.08 ❌ | unknown | Oct 15, 2026 |
| V4 | V1 exact copy + ONLY 2 lines: /tmp heredoc crash fix + error message style matching. Adapters KEPT. All configs = V1. | 0.13 | unknown | Oct 19, 2026 |
| V5 | V4 copy, ONLY change: thinking_budget 4096→1024. Hypothesis: cap thinking blowups that eat 75% of time on failed tasks. | 4/15 diag (=V4) | ~60 min | Oct 25, 2026 |
| V6 | V4 copy, ONLY change: max_output_tokens 16384→8192. Fix: ContextWindowExceededError (32768 - 16384 = only 16384 input tokens). Confirmed in V7 logs: fastapi_12942 crashed at 119s with this exact error. | 4/15 diag (=V4) | ~60 min | Oct 26, 2026 |
| V7 | V4 copy, ONLY change: max_time_minutes 4→5. Hypothesis: extra 60s for no-patch tasks. | 4/15 diag (=V4), same 4 tasks, same 5 no-patch; NO GAIN. Dropped. | ~75 min | Oct 30, 2026 |
| V8 | V4 copy, max_time_minutes 4→6. | 0.12 | unknown | Nov 1, 2026 |
| V9 | V4 copy, removed sub-agent. | 0.12 | unknown | Nov 7, 2026 |
| V10 | V4 copy, timeout=240, calls=28. | 0.13 | unknown | Nov 8, 2026 |
| V11 | V4 copy + behavioral instructions (Emergency Edit, Thinking Discipline, Verify Step). | 0.06 ☠️ | unknown | Nov 8, 2026 |
| V12 | V4 + skills (swe_patterns name bug → kebab-case validation error). | 0.00 ☠️☠️ | unknown | Nov 11, 2026 |
| V13 🏆 | Budget-Fit rewrite: 3-phase prompt (90 lines, 5240B), adapter=main_lora, skills=swe-patterns (kebab), timeout=120, calls=28, time=8min, temp=0.2, thinking=4096, output=8192. | **0.17** | unknown | Nov 13, 2026 |
| V14 | V13 base, removed adapter, added mandatory test-first step, trimmed prompt 5240→4940B. | 0.15 ❌ REGRESSION | unknown | Nov 15, 2026 |
| V15 | V13 base (adapter KEPT). 3 changes: (1) max_tool_calls 28→35, (2) timeout_seconds 120→240, (3) +2 prompt lines: grep-for-wording + anti-loop. Prompt 5240→5451B. | ☠️ NOTEBOOK TIMEOUT (original 240s). Resubmitted as V15b with timeout=120. | — | Nov 17, 2026 |
| V15b | V15 with timeout_seconds reverted to 120. Only 2 changes from V13: (1) calls 28→35, (2) +2 prompt lines. | PENDING | — | Nov 18, 2026 |
| V16 | V13 base. 4 changes: (1) timeout_seconds 120→90, (2) max_tool_calls 28→35, (3) max_time_minutes 8→6, (4) +2 prompt lines from V15. Prompt 5450B. | NOT SUBMITTED | — | Nov 18, 2026 |
| V17 | V16 + temperature 0.2→0.4. 5 changes from V13: timeout 120→90, calls 28→35, time 8→6, temp 0.2→0.4, +2 prompt lines. | **0.13** ❌ REGRESSION | — | Nov 20, 2026 |
| V18 | **V13 EXACT COPY + ONLY temp 0.2→0.4.** Single-variable test. timeout=120, calls=28, time=8, temp=0.4. | **0.17** (NEUTRAL) | — | Nov 20, 2026 |
| V19 | **V13 base + ONLY enhanced SKILL.md** (3417→3980 bytes, +563B). Targeted fix patterns for FastAPI/Rich/Requests. temp=0.2. | **0.17** (NEUTRAL) | — | Nov 25, 2026 |
| V20 | **V13 EXACT COPY + ONLY sampling: temp 0.2→1.0, added top_k=64.** Forum "winning standard" for thinking-mode Gemma 4. All else identical to V13. | PENDING | — | Nov 29, 2026 |

## V2 Changes (from V1)
1. Removed dummy LoRA adapters (agent.yaml, code_analyzer.yaml, adapters/ folder) — they were rank-4, layer-0 only placeholders doing nothing
2. thinking_budget 4096 → 2048 — force shorter thinking to save time per turn (evidence: 4000-char thinking = ~17-19s, so halving should save ~8-9s per turn)
3. Added prompt rule: "Keep thinking under ~80 words, decide next tool call"
4. Added prompt rule: "Make first edit early, refine only if test fails"

## Notes
- Public leaderboard uses ~60 tasks. 1 bug ≈ 0.017 score.
- 0.05 → 0.13 = approximately 3 → 8 bugs fixed.
- V1 run duration unknown — need to check Kaggle submissions tab.
- Daily submission limit: check competition Rules tab.

## V5 Diagnostic Results (Oct 26, 2026)

### Result: 4/15 (same as V4) — thinking_budget 1024 is NEUTRAL
- Thinking cap WORKS: max thoughts 10K→3.5K chars (-65%)
- But freed time goes to unproductive exploration, not fixes
- rich_3278 upgraded: no patch → wrong fix (cap helped reach edit phase)
- rich_4075 regressed: 7 calls → 37 aimless calls (cap freed agent to explore badly)
- fastapi_14616 regressed: wrong file → no patch

### KEY DISCOVERY: 3 tasks finished fast with TIME TO SPARE but wrong fix
- fastapi_14479: 86s (2.7min left!) — error message off by 1 word
- fastapi_14303: 110s (2.3min left!) — agent's fix was 99% identical to official
- rich_3278: 186s (1min left) — wrong regex group edited

### ROOT CAUSE: Agent runs repro scripts but NOT pytest
- All 3 fast-fail tasks created /tmp/repro.py instead of running existing tests
- If pytest caught the wrong fix, agent had time to iterate and fix

### Agent Patch vs Official Patch comparison (6 "right file wrong fix" tasks):
1. fastapi_14479: "Query param" vs official "Query parameter" — 1 WORD different
2. fastapi_14303: IDENTICAL approach (getlist + len check) — may have hit wrong line range
3. fastapi_14361: Fixed different line than official (added isinstance vs added condition to if)
4. requests_7502: Over-fixed (3 places vs official's 1 place)
5. requests_7309: PYTHONPATH bug prevented verification
6. rich_3278: Added to existing regex group vs official added new alternative
| V6 (submitted) | V4 + ONLY max_output_tokens 16384→8192. Intended as crash fix. | 0.10 ❌ (WORSE!) | unknown | Nov 1, 2026 |
| V8 | V4 + ONLY max_time_minutes 4→6. Based on forum research: 0.24 teams use 8min+. We use 6 (safe: 120×6=12hrs). max_output_tokens stays 16384 (V6 proved reducing it HURTS). | TBD | TBD | Nov 1, 2026 |

## V6 Post-Mortem (Score: 0.10 — WORSE than V4's 0.13)
- Only change: max_output_tokens 16384 → 8192
- Hypothesis was: fix ContextWindowExceededError crash for fastapi_12942
- Reality: Reducing output space from 16384 → 8192 tokens HURT more tasks than the crash fix helped
- On full 60-task evaluation, model's output got truncated on complex patches
- LESSON: max_output_tokens 16384 is NEEDED. Do NOT reduce it.
- V6 is NEVER-SELECT (joins V2 and V3)

## V8 Design Rationale
- Forums confirm 0.24 = prompt-only ceiling, no LoRA needed
- Key config differences: 0.24 teams use 8min/240s vs our 4min/120s
- Our diagnostic runs showed 8-9 tasks hitting 4-min timeout with no patch
- max_time_minutes: 6 gives 50% more time; 120×6=720min=12hrs (safe)
- max_time_minutes: 8 would be 120×8=960min=16hrs (risky, tasks could be skipped)
- timeout_seconds stays 120 (one change at a time; save 240 for V9)
- reasoning_content bug fix saved for V9/V10 (needs careful implementation)

## V6, V8 Post-Mortem (Nov 7, 2026)
- V6 (max_output_tokens 8192): 0.10 ← output truncation killed 2+ tasks
- V8 (max_time_minutes 6): 0.12 ← more time didn't help, maybe hurt (agent loops longer)
- Both WORSE than V4 (0.13). Config tweaks are confirmed DEAD.

## Critical Forum Discovery (Nov 7, 2026)
Kaggle forums reveal the REAL difference between 0.13 and 0.24:

1. **Sub-agent = poison.** Multi-agent setups (like our code_analyzer agent_tool) cause:
   - Continuation nudge resets (agent restarts from stage 1)
   - Context duplication (analyzer output floods context)
   - Premature compaction (critical info gets deleted)
   - Forum consensus: single agent > multi-agent for this competition

2. **0.24 baseline is SINGLE agent** with budget-aware prompt, no sub-agents
3. Our code_analyzer uses a SECOND model call, wasting time AND causing context issues

| Version | What Changed | Public Score | Date |
|---------|-------------|-------------|------|
| V9 | V4 + REMOVED code_analyzer sub-agent tool (single agent). Forum-proven fix. | 0.12 ❌ | Nov 7, 2026 |
| V10 | V4 + eval_config: max_tool_calls 40→28 (force decisiveness), timeout_seconds 120→240 (pytest needs time). Sub-agent KEPT (V9 proved removing hurts). | TBD | Nov 8, 2026 |

## V9 Post-Mortem (Score: 0.12 — same/worse than V4's 0.13)
- Only change: removed code_analyzer agent_tool from agent.yaml
- Forum consensus was "single agent > multi-agent" but HARNESS_README says AgentTool isolates context
- Without sub-agent, all read_file outputs flood main agent context → faster compaction → agent forgets
- LESSON: Keep sub-agent. It provides context window isolation.
- Auditor note: 0.13 vs 0.12 may be noise (SD ≈ 0.04 for 60 tasks at ~12%)

## V10 Design Rationale
- HARNESS_README deep dive revealed: default command timeout is 300s, but our 120s overrides it
- Budget warning fires when remaining_tool_calls ≤ 10: with max=40 that's call 30, with max=28 that's call 18
- Earlier budget warning → agent submits sooner instead of looping
- timeout_seconds 240 → pytest/test commands get 4x more time to complete
- max_time_minutes stays 4 (safe: 120×4=480min < 12hr limit)
- Auditor caveat: all config changes may be noise. V10 is low-risk test.

## V11 — System Prompt Surgical Additions (Nov 8, 2026)

### Change from V4
**ONLY `prompts/system.md` changed.** Everything else identical to V4.

### What was added (13 lines, ~200 words):
1. **Step 2.5: Verify Your Theory** (after Step 2, before Step 3)
   - Agent must verify fix correctness before editing
   - Options: grep test file, find similar pattern, reproduce error
   - Targets: 33% "right file, wrong fix" failures (requests_7502, fastapi_14479, etc.)

2. **Thinking Discipline** (new section in Critical Rules)
   - Cap reasoning at 500 words per block
   - Force different approach after 3 file reads with no theory
   - Targets: 27% thinking blowup failures (90-250s per thinking turn)

3. **Emergency Edit Rule** (added to Budget Awareness)
   - Force best-guess edit after 25+ tool calls OR 3+ minutes without editing
   - Targets: No-patch/gave-up failures

### Config (unchanged from V4):
- eval_config: timeout_seconds=120, max_tool_calls=40, max_time_minutes=4, max_turns=80
- sampling: temperature=0.1, top_p=0.95, max_output_tokens=16384, thinking_budget=4096
- Agent: with sub-agent (code_analyzer), with adapters (main_lora, tool_lora)

### Files:
- submission_v11.zip: Leaderboard submission (17 files, no dataset-metadata.json)
- kaggle_dataset_v11.zip: Notebook testing (18 files, with dataset-metadata.json)

### Result: **0.06** ☠️ CATASTROPHIC (down from V4's 0.13)

### V11 Post-Mortem (Nov 13, 2026)
- Leaderboard: 0.06 — WORST score ever, down 54% from V4
- Notebook diagnostic: 4/15 — same as V4 (prompt additions ignored in 15-task test)
- Root cause is NOT context bloat (+270 tokens = 0.8% of 32K window)
- Root cause IS behavioral instructions:
  1. "Emergency Edit Rule" forced premature wrong patches after 25 calls
  2. "Thinking Discipline" (500-word cap) reduced reasoning quality on complex tasks
  3. "Step 2.5" wasted 1 tool call on verification before editing
- LESSON: NEVER add behavioral instructions to system.md. Knowledge is OK, behavior changes KILL.

## V12 — Skills-Based Context Injection (Nov 11, 2026)

### Change from V4
**ONLY addition: `skills/swe_patterns/SKILL.md` + `skills:` reference in agent.yaml.**
Everything else IDENTICAL to V4.

### Design Rationale
- V4-V11 all score 0.13 via prompt/config changes = noise (SD ~0.04)
- V11 proved: model ignores new prompt instructions (10K-char thinking, no emergency edits)
- Harness supports skills/ directory but we NEVER used it
- ADK skills use Progressive Disclosure: frontmatter loaded at startup (minimal tokens), body injected on-demand
- This is fundamentally different from prompt engineering — contextual knowledge injection

### Key Data Driving Design
- `fastapi/dependencies/utils.py` patched in **27/67 (40%)** of FastAPI tasks
- `analyze_param()` patched **15x**, `get_dependant()` patched **12x**
- `fastapi/_compat/v2.py` patched in **13/67 (19%)** of FastAPI tasks
- 5/11 diagnostic failures = "right file, wrong fix" — need repo-specific guidance
- 17/27 deps/utils.py patches are single-file, avg +9/-8 lines

### SKILL.md Content (430 words, 3421 bytes)
1. FastAPI file map: dependencies/utils.py (functions), _compat/v2.py (functions), routing.py, openapi/utils.py
2. Rich file map: console.py, cells.py, segment.py, markdown.py, text.py
3. Requests file map: utils.py, models.py, adapters.py
4. Fix guidelines per repo + universal rules

### Files
- submission_v12.zip: 19 files (leaderboard, no dataset-metadata.json)
- kaggle_dataset_v12.zip: 20 files (notebook, with dataset-metadata.json)

### Result: **0.00** ☠️☠️☠️ CATASTROPHIC — ALL TASKS FAILED TO START
- Root cause: SKILL.md `name: swe-fix-patterns` (hyphens) didn't match directory `swe_patterns` (underscores)
- Error: `ValueError: Skill name 'swe-fix-patterns' does not match directory name 'swe_patterns'`
- This caused `SubmissionValidationError` on EVERY task — agent never even compiled
- FIX APPLIED (Nov 14, 2026): Changed SKILL.md `name` to `swe_patterns`
- LESSON: ADK skill `name` frontmatter MUST EXACTLY match directory name (no hyphens, use underscores)

## V13 — Budget-Fit Single Agent (Nov 13, 2026)

### Change from V4
Complete restructure to match proven 0.24 baseline (honghanhhh's Budget-Fit approach).

### ALL Changes:
1. **system.md REWRITTEN** — Budget-Fit 3-phase workflow (Locate/Fix+Verify/Submit) with:
   - Phase-proportioned budget discipline (not absolute tool call counts)
   - Mandatory "edit before half budget" rule
   - AST syntax check after EVERY edit (`python -c "import ast; ast.parse(...)"`
   - Short pytest gate (`--tb=short -q`)
   - git diff/status pre-submit check
   - Size: 5,240 bytes (V4 was 7,029 = **25% SMALLER**)
2. **Sub-agent REMOVED** — No code_analyzer AgentTool (0.24 teams use single agent)
3. **max_time_minutes: 4 → 8** — Forums confirm 0.24 teams use 8+ min/task (60×8=480min=8hrs, under 12hr limit)
4. **max_tool_calls: 40 → 28** — Forces budget discipline, matches 0.24 baseline
5. **max_output_tokens: 16384 → 8192** — Frees input context: 32K-8K=24K input vs 32K-16K=16K input
6. **temperature: 0.1 → 0.2** — Matches 0.24 baseline (slightly more diverse for better fixes)
7. **skills/swe_patterns/SKILL.md ADDED** — Repo file maps from V12

### Evidence Base (All From Kaggle Forums):
- SequentialAgent KILLS score (0.06-0.08) — harness restart bug [Discussion #754636]
- Budget-Fit single agent = 0.24 without LoRA [Discussion #757588]
- "Edit by Call 12" rule: 87% fail rate if no edit by halfway [Discussion #752848]
- Compaction bug strips function_call/response [Discussion #754783]
- Leaderboard noise: ±1.5-3 tasks (SD ~0.03-0.05) [Discussion #753524]

### Config Summary:
- eval_config: timeout=120s, calls=28, time=8min, turns=80
- sampling: temp=0.2, top_p=0.95, output=8192, thinking=4096
- Agent: single LlmAgent, NO sub-agent, WITH skills, WITH adapters
- Prompt: Budget-Fit 3-phase (25% smaller than V4)

### Files:
- submission_v13.zip: 16 files (leaderboard)

### Result: **0.17** 🏆 NEW BEST (up from V4's 0.13, +2 tasks)

## V14 — Test-First + No Adapter (Nov 15, 2026)

### Change from V13
Three targeted changes based on deep research:

### ALL Changes:
1. **system.md: Test-First Workflow** — Added "Step A: Read test file BEFORE editing" to Phase 2.
   Agent must find and read the relevant test function to understand expected error messages,
   return values, and assertions BEFORE writing the fix. This targets the 40% "right file wrong fix"
   failure category (e.g., fastapi_14479 missed by 1 word: "Query param" vs "Query parameter").
2. **adapter: main_lora REMOVED** — Forum consensus: prompt engineering > LoRA on quantized models.
   Many top teams found adapters neutral/harmful on gemma-4-31b-it-qat-w4a16-ct.
3. **Prompt trimmed** — Removed redundant sections model already knows:
   - Removed "sanity check" fallback (agent knows how)
   - Removed duplicate "find test" line (now in Step A)
   - Minor text compression
   - Size: 4,940 bytes (V13 was 5,240 = **6% smaller**)

### Evidence Base:
- V13 diagnostic: 6/15 = "right file wrong fix" — test-first should fix ~2-3 of these
- fastapi_14479: 1-word error message mismatch, finished in 86s with 2.7 min left
- fastapi_14303: 99% identical to official fix, pytest would've caught the tiny difference
- Forum: "clean prompt engineering yielded more stable results than LoRA adapters"
- SWE-bench research: "TDD/reproduction scripts dramatically increase fix accuracy"

### Config Summary:
- eval_config: timeout=120s, calls=28, time=8min, turns=80 (UNCHANGED from V13)
- sampling: temp=0.2, top_p=0.95, output=8192, thinking=4096 (UNCHANGED from V13)
- Agent: single LlmAgent, NO sub-agent, NO adapter, WITH skills
- Prompt: Test-First 3-phase (6% smaller than V13)

### Files:
- submission_v14.zip: 5 files, 5.9KB (leaderboard — no adapter files)
- kaggle_dataset_v14.zip: 6 files, 6.1KB (notebook testing)

### Result: TBD


## V16 — Top-Team Config Alignment (Nov 18, 2026)

### Change from V13
Two config changes backed by competition forum intel + diagnostic analysis.

### ALL Changes (from V13):
1. **timeout_seconds: 120 → 90** — Hung commands die 30s faster. V15 diagnostic showed 3/10 failed tasks (fastapi_14430, fastapi_14616, rich_3506) had commands hitting timeout, wasting time budget. Faster kill = more time for fix iterations.
2. **max_tool_calls: 28 → 50** — Top-team E9 config uses 50. Forum data: dropping from 50→25 loses 14 tasks. V15 diagnostic proved more calls help: rich_4075 solved at 34 calls (would fail at 28), requests_6644 solved at 35 calls.
3. **Prompt L26: grep-for-wording + anti-loop** — Same as V15. Addresses fastapi_14479 wording mismatch and tool-call repetition loops.
4. **Prompt L79: "120 seconds" → "90 seconds"** — Factual update matching eval_config.

### Evidence Base:
- Forum: E9 baseline (0.24+) uses 50 calls, 60 min, 80 turns. Halving calls to 25 loses 14 tasks.
- V15 diagnostic: 3 tasks had commands that hung at timeout. timeout=90 saves ~30s per hung command.
- V15 diagnostic: 2 tasks (rich_4075, requests_6644) needed >28 calls. 50 gives even more headroom.
- V15 Notebook Timeout proved timeout_seconds is critical — lower is safer for notebook limit.
- Prompt at 5450B (safe, under 6000B danger zone).

### Config Summary:
- eval_config: timeout=90s, calls=50, time=8min, turns=80
- sampling: temp=0.2, top_p=0.95, output=8192, thinking=4096 (UNCHANGED from V13)
- Agent: single LlmAgent, NO sub-agent, WITH adapter (main_lora), WITH skills (UNCHANGED from V13)
- Prompt: Budget-Fit 3-phase + grep-wording + anti-loop (5450B)

### Files:
- submission_v16.zip: 16 files, ~179KB (leaderboard)
- kaggle_dataset_v16.zip: 17 files, ~179KB (notebook)

### Result: TBD


## V17 — Temperature 0.4 (Nov 18, 2026)

### Change from V16
One change: temperature 0.2 → 0.4.

### ALL Changes (from V13):
1. **timeout_seconds: 120 → 90** — (from V16) Faster hung-command kill.
2. **max_tool_calls: 28 → 50** — (from V16) Top-team E9 config.
3. **temperature: 0.2 → 0.4** — NEW. Forum sweep data: temp 0.4 solves 51/129 vs 0.2 solves 48/129 (+3 tasks!). Tied with temp 1.0 as best performer.
4. **Prompt L26: grep-for-wording + anti-loop** — (from V15) Addresses wording + loop issues.
5. **Prompt L79: "90 seconds"** — (from V16) Factual update.

### Evidence Base:
- Forum temperature sweep (community local evaluations):
  - temp 0.0: 47/129
  - temp 0.2: 48/129 (our current)
  - temp 0.4: 51/129 ← +3 tasks!
  - temp 1.0: 51/129 ← tied with 0.4
- Higher temperature helps model "break out of repetitive loops during complex multi-turn code edits" (forum consensus).
- thinking_budget=4096 + include_thoughts=true MUST stay enabled with higher temps (forum finding).

### Config Summary:
- eval_config: timeout=90s, calls=50, time=8min, turns=80 (SAME as V16)
- sampling: temp=0.4, top_p=0.95, output=8192, thinking=4096 (ONLY temp changed from V16)
- Agent: single LlmAgent, NO sub-agent, WITH adapter (main_lora), WITH skills (UNCHANGED)
- Prompt: Budget-Fit 3-phase + grep-wording + anti-loop (5450B, SAME as V16)

### Files:
- submission_v17.zip: 16 files, ~179KB (leaderboard)
- kaggle_dataset_v17.zip: 17 files, ~179KB (notebook)

### Result: TBD


## V15b Post-Mortem — NOTEBOOK TIMEOUT AGAIN (Nov 19, 2026)

### What happened
V15b (timeout=120, calls=35, time=8) also got Notebook Timeout on Kaggle!
Our theory that timeout_seconds=240 was the sole cause was WRONG.

### TRUE Root Cause: max_tool_calls=35 (up from V13's 28)
- 7 extra calls per task × 15s avg per call = 105s extra per task
- ~45 tasks exhaust call budget × 105s = ~79 min extra total
- V13 total ≈ 9.7 hours (safe). V15b total ≈ 11+ hours (OVER!)
- This is COMPOUNDED by V15's timeout=240 making original V15 even worse

### CRITICAL LESSON (MUST NEVER FORGET)
**More calls = more time per task = higher chance of notebook timeout.**
To increase max_tool_calls, you MUST decrease max_time_minutes to compensate!

### Fix Applied to V16 and V17
- max_time_minutes: 8 → 6 (caps failing tasks earlier, saves ~100+ min total)
- All 5 V15 diagnostic solved tasks finished in <5.4 min → safe at time=6
- max_tool_calls: 50 → 35 (50 is too aggressive, 35 proven in diagnostic)
- Budget warning at call 25 (remaining=10) → agent submits with ~1 min left → safe

## V16 Revised Config (Nov 19, 2026)
- eval_config: timeout=90s, calls=35, time=6min, turns=80
- sampling: temp=0.2 (same as V13)
- Prompt: 5450B (same as V15/V16 original)
- Changes from V13: timeout 120→90, calls 28→35, time 8→6, +2 prompt lines

## V17 Revised Config (Nov 19, 2026)
- eval_config: timeout=90s, calls=35, time=6min, turns=80
- sampling: temp=0.4 (forum-proven +3 tasks)
- Prompt: 5450B (same as V16)
- Changes from V13: timeout 120→90, calls 28→35, time 8→6, temp 0.2→0.4, +2 prompt lines


## V17 Post-Mortem — REGRESSION to 0.13 (Nov 20, 2026)

### What happened
V17 scored 0.13 on leaderboard — DOWN from V13's 0.17. It had 5 changes from V13.

### V17 vs V13 Diff (ALL 5 changes):
1. timeout_seconds: 120 → 90
2. max_tool_calls: 28 → 35
3. max_time_minutes: 8 → 6 ← **PRIMARY CULPRIT**
4. temperature: 0.2 → 0.4
5. +2 prompt lines (grep-for-wording + anti-loop)

### Root Cause Analysis
- **max_time_minutes=6 is too aggressive.** V17 diagnostic showed:
  - `rich_4075`: Hit 6:00 time cap with 34/35 calls, NO PATCH. In V15 diagnostic (time=8), this task SOLVED at 5.3min/34 calls.
  - `rich_3278`: Hit 6:00 time cap with 17/35 calls, had patch (320 chars) but didn't submit in time.
- **TWO tasks lost** due to 6-min cap that V13 (8-min) would have solved.
- 1 task gained (rich_4077) due to variance.
- Net: -1 task on diagnostic (4/15 vs V15's 5/15), -2 on leaderboard (0.13 vs 0.17).

### LESSON: Never combine multiple risky changes.
V17 changed 5 things at once → impossible to know which hurt.
V18 goes back to V13 base and changes ONLY ONE thing (temperature).

## V18 — Single-Variable Temp Test (Nov 20, 2026)

### Change from V13
**ONLY ONE CHANGE: temperature 0.2 → 0.4.**
Everything else is BYTE-FOR-BYTE identical to V13.

### Rationale
- V13 is proven at 0.17 (BEST score ever).
- Forum temperature sweep: temp 0.4 solves 51/129 vs 0.2 solves 48/129 (+3 tasks).
- By changing ONLY temperature, we isolate whether temp=0.4 helps or hurts.
- If V18 scores > 0.17 → temp=0.4 is confirmed good.
- If V18 scores < 0.17 → temp=0.4 hurts on leaderboard (forum data was local eval).
- If V18 scores = 0.17 → temp=0.4 is neutral (noise).

### Config Summary:
- eval_config: timeout=120s, calls=28, time=8min, turns=80 (IDENTICAL to V13)
- sampling: temp=0.4, top_p=0.95, output=8192, thinking=4096 (ONLY temp changed)
- Agent: single LlmAgent, WITH adapter (main_lora), WITH skills (swe-patterns) (IDENTICAL to V13)
- Prompt: Budget-Fit 3-phase (5240B) (IDENTICAL to V13, NO extra lines)

### Files:
- submission_v18.zip: 175KB (leaderboard)
- kaggle_dataset_v18.zip: 175KB (notebook)


## V18 Result — Temperature 0.4 is NEUTRAL (Nov 24, 2026)

### Score: 0.17 (identical to V13)
- V13 (temp=0.2) = 0.17
- V18 (temp=0.4) = 0.17
- **Conclusion: Temperature 0.2 vs 0.4 makes NO difference on the leaderboard.**
- Forum sweep data (temp 0.4 = +3 tasks on 129 local eval) doesn't translate to public leaderboard.
- This is likely noise/variance.

## V19 — Enhanced SKILL.md (Nov 25, 2026)

### Change from V13
**ONLY ONE CHANGE: Enhanced SKILL.md** (3417 → 3980 bytes, +563 bytes).
Everything else is BYTE-FOR-BYTE identical to V13 (temp=0.2).

### SKILL.md additions (targeting 6 "wrong fix" failures):
1. **FastAPI wording**: "Query parameter" (never "Query param") + grep instruction
2. **FastAPI analyze_param**: Read FULL if/elif chain, position matters
3. **Rich regex**: Add new alternatives with `|`, never modify existing groups
4. **Requests over-fixing**: Fix ONLY single function in traceback
5. **Universal grep**: `grep -n 'keyword' <file> | head -10` for exact strings
6. **Universal tightened**: "2+ locations" = almost certainly wrong (was "3+")

### Rationale
- Skills use progressive disclosure — injected on-demand, NO prompt bloat
- V11 proved behavioral prompt changes KILL score (0.06)
- V12 proved SKILL.md content is safe (scored 0.00 only due to naming bug)
- V13 proved SKILL.md structure works (0.17 BEST)
- These additions target specific diagnosed failure modes
- Zero risk to notebook timeout (no config changes)

### Config Summary:
- eval_config: timeout=120s, calls=28, time=8min, turns=80 (IDENTICAL to V13)
- sampling: temp=0.2, top_p=0.95, output=8192, thinking=4096 (IDENTICAL to V13)
- Agent: single LlmAgent, WITH adapter (main_lora), WITH enhanced skills (IDENTICAL structure to V13)
- Prompt: Budget-Fit 3-phase (5240B) (IDENTICAL to V13)
- SKILL.md: 63 lines / 3980 bytes (V13 was 60 lines / 3417 bytes)

### Key Finding: Prompt-Only Ceiling = 0.17-0.18
Forum consensus confirms prompt engineering alone caps at 0.17-0.18.
To reach 0.20+, LoRA fine-tuning on successful trajectories is required.
Our current adapter (rank=4, layer 0 only, 213KB) is effectively a placeholder.
Real adapters: rank=16-32, layers 30-59, 50-200MB.


## V19 Result — Enhanced SKILL.md is NEUTRAL (Nov 29, 2026)

### Score: 0.17 (identical to V13 and V18)
- V13 (base) = 0.17
- V18 (temp=0.4) = 0.17
- V19 (enhanced SKILL.md) = 0.17
- **Conclusion: SKILL.md content additions make NO difference on the leaderboard.**
- The model may not be using skills effectively, or the patterns don't match actual leaderboard tasks.
- Three consecutive neutral results confirm: **prompt-only ceiling = 0.17.**

## V20 — Forum "Winning Standard" Sampling (Nov 29, 2026)

### Change from V13
**ONLY sampling parameters changed:**
1. `temperature: 0.2` → `temperature: 1.0`
2. Added `top_k: 64` (was not set before)

Everything else is BYTE-FOR-BYTE identical to V13 (NOT V19 — reverted to V13's original SKILL.md).

### Rationale
- **Forum deep research** revealed the "winning/stable standard" among top competitors (0.20-0.24 range):
  ```yaml
  temperature: 1.0
  top_p: 0.95
  top_k: 64
  ```
- Competitors noted that `temperature: 0.2` makes the model **overly deterministic**, truncating reasoning paths.
- With thinking mode ON (`thinking_budget: 4096`), `temperature: 1.0` gives the model enough **stochastic freedom** to explore diverse reasoning paths before committing to code changes.
- `top_k: 64` constrains token sampling to top-64 candidates, adding controlled diversity.
- Our temp=0.4 test (V18) was neutral, BUT 1.0 is a **completely different regime** — it's not a linear extrapolation.
- **ZERO timeout risk**: No eval_config changes. Same timing math as V13.

### Hypothesis
- temp=0.2 → model always picks the most probable next token → repetitive, narrow exploration.
- temp=1.0 + thinking → model explores multiple reasoning paths in thinking, then acts decisively.
- This could help with the "right file, wrong fix" failures (8/15 in diagnostic) where the model needs to consider alternative approaches.

### Config Summary:
- eval_config: timeout=120s, calls=28, time=8min, turns=80 (IDENTICAL to V13)
- sampling: **temp=1.0**, top_p=0.95, **top_k=64**, output=8192, thinking=4096 (CHANGED)
- Agent: single LlmAgent, WITH adapter (main_lora), WITH skills (swe-patterns) (IDENTICAL to V13)
- Prompt: Budget-Fit 3-phase (5240B) (IDENTICAL to V13)
- SKILL.md: 3417 bytes (V13 original — reverted V19 additions since they were neutral)

### Scoring Expectations:
- **If V20 > 0.17**: temp=1.0 is CONFIRMED better. Lock it in permanently.
- **If V20 = 0.17**: Sampling params are exhausted. LoRA is the ONLY remaining path.
- **If V20 < 0.17**: High temp hurts this model. Revert to V13 forever.

### Files:
- submission_v20.zip: 175KB (leaderboard)
- kaggle_dataset_v20.zip: 175KB (notebook, with dataset-metadata.json)


## V20 Result — REGRESSION in Diagnostic (Nov 30, 2026)
- Diagnostic: **3/15 (0.20)** — lost `rich_2943`, did NOT submit to leaderboard.

## V21 — No-Dummy-Adapter Speedup + Pytest Gate Fix (Dec 1, 2026)
### Changes from V13 (0.17)
1. **Removed zero-weight dummy `main_lora`** (`agent.yaml` + `adapters/` removed → `enable_lora=False`, eliminating ~15–20% vLLM decode overhead; isolated from prompt rewrite unlike V14).
2. **`max_tool_calls`: `28 → 30`** (`eval_config.yaml`, `timeout=120s`, `time=8min`, `turns=80`).
3. **Surgical `prompts/system.md` fixes (`5,240B → 5,672B`)**:
   - Removed `Call get_status() after every 3-4 tool calls` (wasted ~15–30s per check on redundant LLM turns; harness already emits `budget_warning` at `<=10` calls remaining).
   - Required running targeted `tests/test_*.py` via `PYTHONPATH=/workspace/src:/workspace python3 -m pytest ...` before `submit_patch()`, and forbade rationalizing failing tests on target functions (`requests_7309` fix).
4. **Unchanged from V13**: `configs/sampling.yaml` (`temp=0.2, output=8192, thinking=4096`), `skills/swe-patterns/SKILL.md` (`3417B`, kebab-case).

### Files Ready
- `submission_v21.zip` (9,782 bytes raw / root-level `agent.yaml`)
- `kaggle_dataset_v21.zip` (with `dataset-metadata.json`, id `<KAGGLE_USERNAME>/gemma4-agent-v21`)

### Wave 2 Scripts Ready (Kaggle `4x L4`)
- `scripts/kaggle_collect_trajectories.py`: Zero-leakage rollout collection on 81 fast+medium non-diag train tasks (`DIAG_IDS` excluded).
- `scripts/kaggle_train_qlora_4xl4.py`: Multi-GPU `4x L4` QLoRA SFT (`unsloth/gemma-4-31B-it`, NF4, `device_map='balanced'`, `r=16`, 410 `language_model` projections, `<|think|>` turn-mode masking), exporting verified `alpha=8` (`0.5x`) and `alpha=16` adapters.

### V21 Diagnostic Result (Dec 1, 2026) — **5/15 (0.33)** ✅
- Total time across 15 tasks: **3,896s (64.9 min)** — faster than V19 (`3,906s`) even with `calls=30` & more `pytest` runs!
- Resolved (`5/15`): `rich_4077` (143s vs 240s in V19), `fastapi_14616` (NEW solve at 30 calls!), `requests_6644` (144s vs 181s), `rich_2943` (135s vs 141s), `rich_3067` (66s vs 272s — 4x faster!).
- Note on `exit_code=2`: `fastapi_12942`, `14430`, `14361`, `14303` continue hitting sandbox `exit_code=2` (`dirty_equals` / `inline_snapshot` missing in subprocess sandbox) even when `V21` produced official-equivalent logic on `12942`, `14361`, `14303`.
- Action: Submit `submission_v21.zip` in `Dec 1 UTC` slot tonight, then launch `notebooks/1_kaggle_collect_traces.ipynb` (`Save & Run All`, ~4h) for Wave 2 `4x L4` QLoRA.


---

## Final Competition Standings & V22 QLoRA Post-Mortem (Dec 2–3, 2026)

### Complete Public + Private Leaderboard Matrix (All Scored Submissions)

| Version | Private Score | Public Score | Combined Mean | Notes / Outcome |
|---|---:|---:|---:|---|
| Baseline | `0.00` | `0.05` | `0.025` | Untouched starter (`1m, 10 calls, dummy adapters`) |
| V1 | `0.10` | `0.13` | `0.115` | Prompt rewrite + `4m / 40 calls`, `temp=0.1` |
| V2 | `0.12` | `0.12` | `0.120` | Removed dummy adapters, `thinking_budget=2048` |
| V3 | `0.13` | `0.08` | `0.105` | Verbose prompt bloat hurt Public |
| V4 | `0.10` | `0.13` | `0.115` | Clean V1 + `/tmp` heredoc + error style rule |
| V6 | `0.13` | `0.10` | `0.115` | `max_output_tokens=8192` |
| **V8** | **`0.18`** | `0.12` | `0.150` | V4 + `max_time_minutes=6` (`code_analyzer` sub-agent + `16384`) |
| V9 | `0.08` | `0.12` | `0.100` | Removed `code_analyzer` without adding `SKILL.md` |
| V10 | `0.06` | `0.13` | `0.095` | `timeout=240s, calls=28, time=4m` |
| V11 | `0.13` | `0.06` | `0.095` | Strict behavioral rules caused prompt overload |
| V12 | `0.00` | `0.00` | `0.000` | `swe_patterns` underscore skill naming error |
| **V13 🏆** | **`0.18`** | **`0.17`** | **`0.175`** | **Best Overall Generalist** — clean 90-line prompt + kebab `swe-patterns` + `temp=0.2` |
| V14 | `0.12` | `0.15` | `0.135` | Mandatory read-test-before-edit wasted calls |
| V15 / V15.2 | — | — | — | `Notebook Timeout` (`calls=35, time=8m`) |
| V17 | `0.08` | `0.13` | `0.105` | `time=6m` cut solvable tasks + 5 simultaneous changes |
| V18 | `0.13` | `0.17` | `0.150` | V13 + `temp=0.4` |
| V19 | `0.13` | `0.17` | `0.150` | V13 + dev-tailored `SKILL.md` rules (overfit Private split) |
| V20 | — | — | — | `3/15` diag (`temp=1.0, top_k=64`), `Notebook Timeout` on LB |
| **V21** | `0.12` | **`0.20`** | **`0.160`** | **Best Public & Local (`5/15`, `64.9m`)** — No LoRA + `calls=30` + targeted pytest |

### V22 QLoRA Training & Held-Out Benchmark (`Dec 2, 2026`)
- **Dataset:** `232` trajectories (`22` native weighted `3x` = `66` + `166` frontier teacher traces; `2,018,319` tokens, `460,353` supervised tokens).
- **Training (`4x L4` QLoRA `r=16`, `410` language_model layers):**
  - Preflight longest-sequence (`13,864` tokens) fwd+bwd PASS in `166.2s`, `offload=False`, peak VRAM `[14.61, 17.40, 13.37, 0.0] GiB`.
  - Loss `1.4646 -> 0.6791` over `28` optimizer steps (`212.3m` wall-clock cap); `410/410` non-zero `lora_B` tensors verified.
- **Held-Out 15-Task Benchmark (`V22 alpha8`):** **`3/15 (0.20)`** in **`5,180.8s (86.3 min)`** vs **`V21`'s `5/15 (0.33)`** in **`3,896s (64.9 min)`**.
  - Resolved (`3`): `fastapi_14616` (`489s`), `rich_2943` (`57s`), `rich_3067` (`477s` — `7.2x` slower than `V21`'s `66s`).
  - Root cause: `410`-projection LoRA Punica overhead on W4A16 + longer teacher `<|channel>thought` style triggered 5 timeouts (`requests_7502`, `rich_4077`, `fastapi_12942`, `requests_6644`, `rich_3506`), despite `100%` file localization (`Wrong file edited: 0`). Retained **`V21` (`5/15`)** over submitting `V22`.
