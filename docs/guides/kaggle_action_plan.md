# Kaggle Action Plan — V2

> [!NOTE]
> **Historical V2 Working Note (Oct 14, 2026):** Preserved for experiment lineage. For current plug-and-play packaging and benchmarking, follow the top-level [`README.md`](../../README.md) and `scripts/build_submission.py`.

## PART A: Submit V2 for Scoring (5 min)

> This gives you the official public leaderboard score.

1. Go to: https://www.kaggle.com/competitions/gemma-4-developer-agent
2. Click **"Submit Predictions"** or **"Late Submission"** (whichever is visible)
3. Upload `submission_v2.zip` (6.2 KB, at `~/PycharmProjects/gemma4-agent/submission_v2.zip`)
4. In the description field, type: `v2_no_adapters_think2048`
5. Submit and wait for score

**Check these on the competition page while waiting:**
- **Rules tab** → Daily submission limit (how many per day?)
- **My Submissions tab** → V1's run duration (how long did it take?)
- Write both numbers down

---

## PART B: Notebook Test (debug logs, separate from submission)

> This does NOT affect your leaderboard score. It lets you SEE what the agent does.

### B1: Upload V2 as Private Dataset
1. Go to: https://www.kaggle.com/datasets
2. Click **"+ New Dataset"**
3. Choose **"Upload Files"** → drag the FOLDER `kaggle_dataset_v2/` from `~/PycharmProjects/gemma4-agent/kaggle_dataset_v2/`
4. Name it `gemma4-agent-v2`
5. Set visibility to **Private**
6. Click Create

### B2: Open the Starter Notebook
1. Go to the competition page → **Code** tab
2. Find "Getting Started: Gemma 4 Developer Agent" by Ryan Holbrook
3. Click **"Copy & Edit"**

### B3: Settings (BEFORE running any cell)
- **Accelerator**: L4 x 4 (NOT T4, NOT P100)
- **Internet**: OFF
- **Environment**: Pin to original (not "latest") — check Settings gear icon
- **Add Input**: 
  - Your private dataset `gemma4-agent-v2` (Add Data → search your datasets)
  - If model weights missing, add the Gemma 4 model too

### B4: Change ONLY These 2 Cells

**Cell 2 (config cell):**
```python
MODEL_NAME = 'gemma-4-31b-it-qat-w4a16-ct'
SAMPLE_SUBMISSION_SRC = Path('/kaggle/input/gemma4-agent-v2')
```
NOTE: The exact path depends on your dataset slug. First run this to check:
```python
import os
for d in os.listdir('/kaggle/input'):
    print(d, '->', os.listdir(f'/kaggle/input/{d}')[:5])
```
`agent.yaml` must be directly visible (not inside a subfolder).

**Cell 5 (tasks cell):**
```python
SAMPLE_TASKS = tasks[::13][:10]
```
Why `[::13]` instead of `[:10]`? First 10 tasks are ALL fastapi. `[::13]` picks every 13th task, giving you a mix of fastapi + rich + requests.

### B5: Run All Cells
- vLLM server startup: ~10-20 min
- Each task: ~6-8 min (estimate)
- Total for 10 tasks: ~1-2 hours
- GPU quota: L4x4 costs 2x, so ~2-4 quota hours

### B6: What to Look For in Results
After run completes, check the output/results:

| Check | What to look for |
|-------|-----------------|
| `duration_seconds` per task | Is 4 min enough or hitting limit? |
| `tool_calls` per task | Using all 40 or finishing in <15? |
| First edit turn | Turn 1-3 = good, Turn 8+ = too much exploring |
| Graph tools used? | search_similar_code, get_code_neighbors in traces |
| NO_PATCH tasks | Tasks that ended without any edit = wasted |
| Test failures | Wrong file? Wrong fix? Timeout? |

---

## PART C: After Both Complete

Send me:
1. V2 public score
2. V1 run duration (from My Submissions)
3. Daily submission limit
4. Notebook results for 10 tasks (duration, tool_calls, patches)
5. 1-2 failed task traces (copy-paste the interesting parts)

With this data, V3 will be based on EVIDENCE, not guesses.
