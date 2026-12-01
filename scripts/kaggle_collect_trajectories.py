"""
Kaggle 4x L4 Wave 2A: Native Trajectory Collection Script (Zero-Leakage Train Fold).

Run this inside the Kaggle 4x L4 diagnostic notebook AFTER:
  1. Cell 3 (wheelhouse install)
  2. Cell 5 (set SAMPLE_SUBMISSION_SRC = Path('/kaggle/input/datasets/<YOUR_KAGGLE_USERNAME>/gemma4-agent-v21'))
  3. Cell 7 (graph/embeddings dirs)
  4. Cell 9 (vLLM server started)

It automatically:
  - Excludes all 15 DIAG_IDS validation tasks (keeps them strictly unseen!)
  - Prioritizes the fastest small+medium non-diagnostic tasks (<3000-char official patches)
  - Respects a safe wall-clock cap (default 240 min = ~4h wall / ~8-9 L4x4 quota hrs)
  - Saves resolved traces + manifest incrementally to /kaggle/working/train_rollouts/
"""

import asyncio
import concurrent.futures
import json
import time
from pathlib import Path
import yaml
from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.apps._configs import EventsCompactionConfig
from swegemma.config import EvalConfig, build_submission_limits
from swegemma.evaluate import Evaluator

# --- TUNING KNOBS ---
MAX_PATCH_CHARS = 3000          # 81 fastest non-diag tasks (<1200ch=54, 1200-3000ch=27)
MAX_WALL_MINUTES = 240          # Stop cleanly after 4h wall clock (~8-9 quota hrs)
TASK_TIME_CAP_MINUTES = 4.5     # Keep rollouts crisp & under 14k tokens
TASK_MAX_CALLS = 28
TEMPERATURE_OVERRIDE = None     # Optional float (e.g. 0.4 or 0.6) to override sampling.yaml temp
OUT_DIR = Path('/kaggle/working/train_rollouts')
OUT_DIR.mkdir(parents=True, exist_ok=True)

DIAG_IDS = {
    'rich_2943', 'rich_3067', 'rich_3278', 'fastapi_12942', 'fastapi_14479',
    'fastapi_14430', 'requests_6644', 'rich_3506', 'rich_4075', 'fastapi_14616',
    'fastapi_14303', 'requests_7309', 'rich_4077', 'fastapi_14361', 'requests_7502',
}


def run_sync(coro_or_fn, *args, **kwargs):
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


# Optionally override temperature for diversity rollouts (Pass 2)
if TEMPERATURE_OVERRIDE is not None:
    sampling_path = AGENT_DIR / 'configs' / 'sampling.yaml'
    s_cfg = yaml.safe_load(sampling_path.read_text(encoding='utf-8')) or {}
    s_cfg['temperature'] = float(TEMPERATURE_OVERRIDE)
    sampling_path.write_text(yaml.safe_dump(s_cfg, sort_keys=False), encoding='utf-8')
    print(f'Overrode temperature to {TEMPERATURE_OVERRIDE}')

# Filter non-diagnostic train-fold tasks sorted by official patch size (shortest = highest yield/hr)
train_candidates = [
    t for t in tasks
    if t.instance_id not in DIAG_IDS and len(getattr(t, 'patch', '') or '') < MAX_PATCH_CHARS
]
train_candidates.sort(key=lambda t: len(getattr(t, 'patch', '') or ''))
print(f'Selected {len(train_candidates)} non-diagnostic train-fold tasks (max_patch_chars={MAX_PATCH_CHARS})')

# Skip any task already finished if resuming
results_jsonl = OUT_DIR / 'results' / 'task_results.jsonl'
already_done = set()
resolved_ids = set()
if results_jsonl.is_file():
    for line in results_jsonl.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
            iid = rec.get('instance_id') or rec.get('id')
            if iid:
                already_done.add(iid)
                if rec.get('resolved'):
                    resolved_ids.add(iid)
        except Exception:
            pass
print(f'Resuming: {len(already_done)} done, {len(resolved_ids)} already resolved')

limits, gen_constraints = build_submission_limits()
eval_config = EvalConfig(
    tasks_path=TASKS_PATH,
    snapshots_dir=DATA_DIR / 'snapshots',
    results_dir=OUT_DIR / 'results',
    submission_dir=AGENT_DIR,
    models=models,
    sandbox='subprocess',
    timeout_seconds=120,
    verification_timeout_seconds=300,
    max_time_minutes=TASK_TIME_CAP_MINUTES,
    max_tool_calls=TASK_MAX_CALLS,
    max_turns=80,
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

start_wall = time.time()
manifest_path = OUT_DIR / 'resolved_traces_manifest.json'
manifest = []
if manifest_path.is_file():
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))

pending = [t for t in train_candidates if t.instance_id not in already_done]
for idx, task in enumerate(pending, start=1):
    elapsed_min = (time.time() - start_wall) / 60.0
    if elapsed_min >= MAX_WALL_MINUTES:
        print(f'\nReached MAX_WALL_MINUTES={MAX_WALL_MINUTES}. Stopping cleanly.')
        break

    print(f'\n[{idx}/{len(pending)} | elapsed={elapsed_min:.1f}m | resolved={len(resolved_ids)}] {task.instance_id}...')
    res = run_sync(evaluator.evaluate_task, task=task, task_index=idx, total_tasks=len(pending))

    trace_file = OUT_DIR / 'results' / 'traces' / f'trace_{task.instance_id}.json'
    if not trace_file.is_file():
        matches = list((OUT_DIR / 'results').rglob(f'*{task.instance_id}*.json'))
        trace_file = matches[0] if matches else trace_file

    # Extra fallback in case trace object is returned on result instead of written to disk
    if res.resolved and not trace_file.is_file():
        for attr in ('trace', 'session_trace'):
            obj = getattr(res, attr, None)
            if obj is not None:
                trace_file.parent.mkdir(parents=True, exist_ok=True)
                data = obj.model_dump() if hasattr(obj, 'model_dump') else (obj.to_dict() if hasattr(obj, 'to_dict') else obj)
                trace_file.write_text(json.dumps(data, default=str), encoding='utf-8')
                print(f'  [Fallback] Saved trace from res.{attr} -> {trace_file.name}')
                break

    if res.resolved and not trace_file.is_file():
        print(f'  [WARN] Resolved {task.instance_id} but trace file missing! Contents of results/: {[p.name for p in (OUT_DIR / "results").rglob("*")][:15]}')

    if res.resolved and trace_file.is_file():
        if not resolved_ids:
            try:
                sample_keys = list(json.loads(trace_file.read_text(encoding='utf-8')).keys())
                print(f'  [Schema Check] First trace keys: {sample_keys}')
            except Exception:
                pass
        resolved_ids.add(task.instance_id)
        manifest.append({
            'instance_id': task.instance_id,
            'repo': task.repo,
            'duration_seconds': round(res.duration_seconds, 1),
            'tool_calls': res.tool_calls,
            'trace_path': str(trace_file),
        })
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        print(f'  ✅ RESOLVED! Saved trace ({len(resolved_ids)} total resolved)')
    else:
        print(f'  ❌ resolved={res.resolved}, calls={res.tool_calls}, time={res.duration_seconds:.0f}s')

print('\n' + '=' * 60)
print(f'Collection finished. Total resolved traces: {len(resolved_ids)}')
print(f'Manifest saved to: {manifest_path}')
print('Next: Upload /kaggle/working/train_rollouts/results/traces + manifest as a Kaggle Dataset (or keep in /kaggle/working) for QLoRA training.')
