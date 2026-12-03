# V2 Kaggle Notebook Test Plan

> [!NOTE]
> **Historical V2 Working Note (Oct 14, 2026):** Early V2 diagnostic guide kept for historical context. Current benchmark workflow uses `notebooks/3_kaggle_benchmark_v22.ipynb` and `scripts/build_submission.py`.

## 1. Upload V2 as a Private Kaggle Dataset

Copy the **contents** of `submission_v2/` (not the zip) into a folder for upload:

```bash
mkdir -p kaggle_dataset_v2
cp -r submission_v2/* kaggle_dataset_v2/
ls kaggle_dataset_v2/
# Should show: agent.yaml  configs/  eval_config.yaml  prompts/  skills/  sub_agents/
```

Upload `kaggle_dataset_v2/` as a **PRIVATE** Kaggle dataset (folder upload, not a zip).
Name it something like `gemma4-agent-v2`.

## 2. Notebook Cell Edits

Open the "Getting Started: Gemma 4 Developer Agent" notebook. Make these changes:

**Cell: Model Name** (keep 31B, do NOT change to 12B)
```python
MODEL_NAME = 'gemma-4-31b-it-qat-w4a16-ct'
```

**Cell: Submission Source** — first discover the actual path:
```python
import os
# Print all available input datasets to find the exact path
for d in os.listdir('/kaggle/input'):
    print(d, os.listdir(f'/kaggle/input/{d}'))
```
Then set:
```python
SAMPLE_SUBMISSION_SRC = '/kaggle/input/<your-dataset-name>'
# agent.yaml must be directly inside this path (not in a subfolder)
```

**Cell: Task Count** — limit to 10 tasks for the test run:
```python
SAMPLE_TASKS = tasks[:10]
```

## 3. Results Checklist (for each of the 10 tasks)

After the run completes, check the results folder. For each task, answer:

| Question | Where to Look |
|----------|--------------|
| Did it call graph tools (search_similar_code, get_code_neighbors)? | traces/ — look for tool_call entries |
| When did the first edit happen (which turn number)? | traces/ — find first edit_file or write_file call |
| Thinking time per turn (seconds)? | traces/ — check timestamps between turns |
| Did it end with a patch (patch_size > 0)? | patches/ — check if non-empty |
| If tests failed, why? (wrong file, wrong fix, timeout) | test_outputs/ — read pytest output |
| Did it call get_status()? | traces/ — look for get_status calls |
| Did it waste turns reading irrelevant files? | traces/ — count read_file calls before first edit |
| Total time for this task? | results summary or timestamps |

## 4. Key Metrics to Record

After all 10 tasks:
- Total wall-clock time for 10 tasks
- Number of tasks with patch_size > 0
- Number of tasks that passed tests
- Average turns per task
- Average thinking chars per turn
- Any tasks that timed out (hit 4-minute limit)
