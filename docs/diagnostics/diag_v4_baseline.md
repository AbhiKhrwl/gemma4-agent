# V4 Diagnostic Baseline — 15 Practice Tasks (thinking_budget=4096)

## Summary
- **Resolved:** 4/15 (0.27 on practice set)
- **Leaderboard score:** 0.13
- **Timeouts (hit 240s cap):** 8/15
- **Config:** thinking_budget=4096, temp=0.1, 4min/40calls

## Per-Task Results

| Task ID | Outcome | Time (s) | Tool Calls | Max Thought (chars) | Notes |
|---------|---------|----------|------------|---------------------|-------|
| rich_4077 | ✅ Resolved | ~150s | moderate | ~3100 | Fast, clean solve |
| rich_2943 | ✅ Resolved | ~160s | moderate | ~3100 | Fast, clean solve |
| rich_3067 | ✅ Resolved | ~155s | moderate | ~2800 | Fast, clean solve |
| requests_6644 | ✅ Resolved | ~165s | moderate | ~3000 | Edited "wrong" file but still resolved |
| rich_4075 | ❌ No patch | ~240s | 7 | ~10000 | Thinking blowup consumed all time |
| fastapi_12942 | ❌ No patch | ~240s | low | ~8000 | Thinking blowup |
| fastapi_14430 | ❌ No patch | ~240s | 3 | ~10000 | 2-3 huge thinks (85-117s each) |
| rich_3506 | ❌ No patch | ~240s | 2 | ~8500 | Thinking blowup, barely any tool calls |
| rich_3278 | ❌ No patch | ~240s | 3 | ~9000 | Thinking blowup |
| requests_7502 | ❌ Wrong fix | ~240s | moderate | moderate | Right file, wrong change |
| requests_7309 | ❌ Wrong fix | ~240s | moderate | moderate | Right file, wrong change |
| fastapi_14479 | ❌ Wrong fix | ~240s | moderate | moderate | Right file, wrong change |
| fastapi_14361 | ❌ Wrong fix | ~240s | moderate | moderate | Right file, wrong change |
| fastapi_14303 | ❌ Wrong fix | ~240s | moderate | moderate | Right file, wrong change |
| fastapi_14616 | ❌ Wrong file | ~240s | moderate | moderate | Edited wrong file entirely |

## Key Findings
1. **Thinking blowup = #1 problem.** 5 "no patch" tasks lost 75%+ of time in 2-3 massive thinking turns (8-10K chars, ~110s each).
2. **Solved tasks are fast.** All 4 solved in 2-2.7 min with thoughts under ~3100 chars.
3. **Tool calls NEVER hit 40 limit.** TIME is the bottleneck.
4. **31B speed:** ~90 chars/s ≈ 22 tokens/s for thinking.

## V5 Hypothesis
Reducing thinking_budget from 4096 → 1024 should:
- Cap the 8-10K char blowups → more time for tool calls
- NOT hurt solved tasks (their thoughts were ~800 tokens, within 1024)
- Convert some "no patch" → actual patches (even if imperfect)

## Metrics to Watch in V5 Diagnostic
- no-patch count (V4: 5) — should decrease
- timeout count (V4: 8) — should decrease
- resolved count (V4: 4) — should stay same or increase
- average thought length — should cap around 4000 chars
