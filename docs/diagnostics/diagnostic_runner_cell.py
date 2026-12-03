"""
=================================================================
DIAGNOSTIC CELL 5 — Replace the ENTIRE existing Cell 5 with this
=================================================================
This runs 15 tasks and creates a diagnostic CSV + failure analysis.
Run time: ~60 min + 6 min server start = ~66 min total.
Quota cost: ~2.2 L4x4 quota hours.

BEFORE running:
1. Cell 2: Change SAMPLE_SUBMISSION_SRC to your V4 dataset path:
   SAMPLE_SUBMISSION_SRC = Path('/kaggle/input/datasets/<KAGGLE_USERNAME>/gemma4-agent-v21')
2. Cell 3: Run as-is (graph setup)
3. Cell 4: Run as-is (vLLM server start — wait for "vLLM server started")
4. Then run THIS cell
"""

import asyncio
import concurrent.futures
import re
import pandas as pd
import yaml
from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.apps._configs import EventsCompactionConfig
from swegemma.config import EvalConfig, build_submission_limits
from swegemma.evaluate import Evaluator


def run_sync(coro_or_fn, *args, **kwargs):
    """Run an async coroutine synchronously inside a notebook event loop."""
    if callable(coro_or_fn) and not asyncio.iscoroutine(coro_or_fn):
        fn = lambda: coro_or_fn(*args, **kwargs)
    else:
        fn = lambda: coro_or_fn
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop is not None and loop.is_running():
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(lambda: asyncio.run(fn())).result()
    return asyncio.run(fn())


# ===== STEP 1: Read eval_config from submission =====
eval_config_file = next(
    (c for name in ('eval_config.yaml', 'eval_config.yml') if (c := AGENT_DIR / name).is_file()),
    None,
)
raw_eval_cfg = (
    yaml.safe_load(eval_config_file.read_text(encoding='utf-8')) or {}
    if eval_config_file is not None
    else {}
)
eval_section = raw_eval_cfg.get('evaluation', raw_eval_cfg)

timeout_seconds = int(eval_section.get('timeout_seconds', 300))
verification_timeout_seconds = int(eval_section.get('verification_timeout_seconds', 300))
max_tool_calls = int(eval_section.get('max_tool_calls', 100))
max_time_minutes = float(eval_section.get('max_time_minutes', 60.0))
turns_raw = eval_section.get('max_turns', eval_section.get('max_llm_calls'))
max_turns = int(turns_raw) if turns_raw is not None else None

print(f"Config: timeout={timeout_seconds}s, calls={max_tool_calls}, time={max_time_minutes}min, turns={max_turns}")


# ===== STEP 2: Select 15 diagnostic tasks =====
DIAG_IDS = [
    # EASY (1 file, 1-3 lines, good description — agent MUST fix these)
    'rich_2943',        # +1 line, 473ch desc
    'rich_3067',        # +1 line, 584ch desc
    'rich_3278',        # +1 line, 1216ch desc
    'fastapi_12942',    # +3 lines, 1392ch desc
    'fastapi_14479',    # +1 line, 2455ch desc, has filepath+traceback
    'fastapi_14430',    # +2 lines, 335ch desc, has filepath
    'requests_6644',    # +3 lines, 295ch desc
    # MEDIUM (1 file, 6-15 lines — good test of core ability)
    'rich_3506',        # +15 lines, 115ch desc
    'rich_4075',        # +12 lines, 101ch desc
    'fastapi_14616',    # +10 lines, 1176ch desc
    'fastapi_14303',    # +6 lines, 2644ch desc
    'requests_7309',    # +6 lines, 406ch desc
    # SPARSE (tiny description — diagnostic for vague tasks)
    'rich_4077',        # +3 lines, 66ch desc — "proxy isatty"
    'fastapi_14361',    # +1 line, 96ch desc
    'requests_7502',    # +3 lines, 67ch desc
]

SAMPLE_TASKS = [t for t in tasks if t.instance_id in DIAG_IDS]
print(f"Running {len(SAMPLE_TASKS)} diagnostic tasks (expect ~60 min)")

# Verify all tasks found
found_ids = {t.instance_id for t in SAMPLE_TASKS}
missing = set(DIAG_IDS) - found_ids
if missing:
    print(f"WARNING: {len(missing)} tasks not found: {missing}")


# ===== STEP 3: Configure evaluator =====
limits, gen_constraints = build_submission_limits()

eval_config = EvalConfig(
    tasks_path=TASKS_PATH,
    snapshots_dir=DATA_DIR / 'snapshots',
    results_dir=WORKING_DIR / 'results',
    submission_dir=AGENT_DIR,
    models=models,
    sandbox='subprocess',
    timeout_seconds=timeout_seconds,
    verification_timeout_seconds=verification_timeout_seconds,
    max_time_minutes=max_time_minutes,
    max_tool_calls=max_tool_calls,
    max_turns=max_turns,
    limits=limits,
    generation_constraints=gen_constraints,
    adapter_manifest=adapters,
    context_cache_config=ContextCacheConfig(min_tokens=2048, ttl_seconds=1800, cache_intervals=10),
    events_compaction_config=EventsCompactionConfig(
        compaction_interval=15,
        overlap_size=2,
        token_threshold=14336,
        event_retention_size=5,
    ),
    graph_dir=GRAPH_DIR,
    embeddings_dir=EMBEDDINGS_DIR,
    wheels_dir=DATA_DIR / 'wheels',
    verbose=False,
)

evaluator = Evaluator(eval_config)


# ===== STEP 4: Run evaluation with diagnostic tracking =====
def files_in(diff_text):
    """Extract file paths from a unified diff."""
    return set(re.findall(r'^\+\+\+ b/(.+)$', diff_text or '', flags=re.M))

rows = []
patches = {}
predictions = []

for idx, task in enumerate(SAMPLE_TASKS, start=1):
    print(f'\n[{idx}/{len(SAMPLE_TASKS)}] Evaluating {task.instance_id} ({task.repo})...')
    
    result = run_sync(
        evaluator.evaluate_task,
        task=task,
        task_index=idx,
        total_tasks=len(SAMPLE_TASKS),
    )
    
    agent_patch = (result.agent_patch or '').strip()
    official_patch = getattr(task, 'patch', '') or ''
    
    # Track results
    agent_files = files_in(agent_patch)
    official_files = files_in(official_patch)
    same_file = bool(agent_files & official_files)
    
    row = {
        'id': task.instance_id,
        'repo': task.repo.split('/')[-1],
        'resolved': result.resolved,
        'exit_code': result.test_exit_code,
        'tool_calls': result.tool_calls,
        'duration_s': round(result.duration_seconds),
        'patch_chars': len(agent_patch),
        'same_file': same_file,
        'agent_files': sorted(agent_files),
        'official_files': sorted(official_files),
    }
    rows.append(row)
    patches[task.instance_id] = agent_patch
    
    # Save incrementally
    pd.DataFrame(rows).to_csv('/kaggle/working/diag.csv', index=False)
    predictions.append({'id': task.instance_id, 'prediction': agent_patch if agent_patch else 'NO_PATCH'})
    
    status = '✅' if result.resolved else '❌'
    file_match = '📁✅' if same_file else ('📁❌' if agent_patch else '📁⚠️ NO PATCH')
    print(f'  {status} resolved={result.resolved}, calls={result.tool_calls}, '
          f'time={result.duration_seconds:.0f}s, patch={len(agent_patch)}ch, {file_match}')


# ===== STEP 5: Display results =====
df = pd.DataFrame(rows)
print("\n" + "="*80)
print("DIAGNOSTIC RESULTS")
print("="*80)
display(df)

# Summary stats
resolved = df['resolved'].sum()
total = len(df)
print(f"\n{'='*40}")
print(f"RESOLVED: {resolved}/{total} ({resolved/total:.2f})")
print(f"{'='*40}")

# Categorize failures
failed = df[~df['resolved']]
if len(failed) > 0:
    no_patch = failed[failed['patch_chars'] == 0]
    wrong_file = failed[(failed['patch_chars'] > 0) & (~failed['same_file'])]
    right_file_wrong_fix = failed[(failed['patch_chars'] > 0) & (failed['same_file'])]
    timeout = failed[failed['duration_s'] >= max_time_minutes * 60 * 0.9]  # within 90% of max time
    
    print(f"\nFAILURE CATEGORIES ({len(failed)} failed tasks):")
    print(f"  📭 No patch at all: {len(no_patch)} tasks → {list(no_patch['id'])}")
    print(f"  📁❌ Wrong file edited: {len(wrong_file)} tasks → {list(wrong_file['id'])}")
    print(f"  📁✅ Right file, wrong fix: {len(right_file_wrong_fix)} tasks → {list(right_file_wrong_fix['id'])}")
    print(f"  ⏰ Timeout (>{max_time_minutes*60*0.9:.0f}s): {len(timeout)} tasks → {list(timeout['id'])}")
    
    print(f"\n{'='*40}")
    print("COPY EVERYTHING ABOVE AND SEND TO YOUR AGENT")
    print(f"{'='*40}")

# Also create submission df for scoring
submission_df = pd.DataFrame(predictions, columns=['id', 'prediction'])
