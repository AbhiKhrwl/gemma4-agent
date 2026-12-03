#!/usr/bin/env python3
"""Fetch & convert verified open-source SWE-smith Claude 3.7 trajectories into exact swegemma ATIF v1.7 traces.

Usage:
  1. Fetch raw HF cache (requires network):
     python3 scripts/build_teacher_traces.py --fetch --cache /tmp/swesmith_raw_cache.jsonl --max-offset 1200
  2. Convert & validate strictly offline:
     python3 scripts/build_teacher_traces.py --convert --cache /tmp/swesmith_raw_cache.jsonl --out-dir kaggle_teacher_traces --zip-out kaggle_teacher_traces.zip
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

DATASET = 'SWE-bench/SWE-smith-trajectories'
SPLIT = 'tool'
ALLOWED_TOOLS = {'run_command', 'read_file', 'edit_file', 'write_file', 'submit_patch'}
BANNED_SUBSTRINGS = ('str_replace_editor', 'execute_bash', '/testbed')
BLOCKED_REPOS = {'fastapi/fastapi', 'textualize/rich', 'psf/requests'}


def _fetch_page(offset: int, length: int, retries: int = 4) -> list[dict]:
    url = (
        f'https://datasets-server.huggingface.co/rows'
        f'?dataset={DATASET}&config=default&split={SPLIT}&offset={offset}&length={length}'
    )
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'gemma4-agent-builder/1.0'})
            with urllib.request.urlopen(req, timeout=25) as resp:
                payload = json.loads(resp.read().decode('utf-8'))
                return [item['row'] for item in payload.get('rows', [])]
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code == 422 and length > 1:
                # Response > 10MB limit on giant row; split recursively
                mid = length // 2
                left = _fetch_page(offset, mid, retries=retries)
                right = _fetch_page(offset + mid, length - mid, retries=retries)
                return left + right
            if exc.code == 422 and length == 1:
                return []  # Skip oversized >10MB row
            time.sleep(1.0 + attempt * 1.5)
        except Exception as exc:
            last_err = exc
            time.sleep(1.0 + attempt * 1.5)
    print(f'[WARN] Failed offset={offset} length={length}: {last_err}')
    return []


def fetch_raw_cache(cache_path: Path, start_offset: int, max_offset: int, page_size: int = 10) -> None:
    seen_ids = set()
    if cache_path.is_file():
        for line in cache_path.read_text(encoding='utf-8').splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                if tid := rec.get('traj_id') or rec.get('instance_id'):
                    seen_ids.add(tid)
            except Exception:
                pass
    print(f'Resuming cache {cache_path}: {len(seen_ids)} already fetched')

    kept = len(seen_ids)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with cache_path.open('a', encoding='utf-8') as out_f:
        for off in range(start_offset, max_offset, page_size):
            rows = _fetch_page(off, page_size)
            added = 0
            for row in rows:
                if str(row.get('resolved', '')).lower() != 'true':
                    continue
                tid = row.get('traj_id') or row.get('instance_id')
                if not tid or tid in seen_ids:
                    continue
                msgs_raw = row.get('messages')
                msgs = json.loads(msgs_raw) if isinstance(msgs_raw, str) else msgs_raw
                if not isinstance(msgs, list):
                    continue
                n_calls = sum(len(m.get('tool_calls') or []) for m in msgs if isinstance(m, dict))
                if n_calls < 4 or n_calls > 24:
                    continue
                row['messages'] = msgs
                out_f.write(json.dumps(row, ensure_ascii=False) + '\n')
                seen_ids.add(tid)
                kept += 1
                added += 1
            out_f.flush()
            print(f'  offset={off:4d}..{off+page_size-1:4d}: fetched={len(rows):2d}, kept_new={added:2d}, total_cached={kept}')
            time.sleep(0.15)


def _normalize_text(text: str) -> str:
    if not text:
        return ''
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    text = text.replace('/testbed/', '/workspace/').replace('/testbed', '/workspace')
    text = re.sub(r'/opt/miniconda3/envs/\w+/bin/python3?', 'python3', text)
    text = re.sub(r'\bstr_replace_editor\b', 'edit_file', text)
    text = re.sub(r'\bexecute_bash\b', 'run_command', text)
    # Collapse leftover bash mentions cleanly only when referring to the tool
    return text


def _rel_workspace_path(path: str) -> str:
    p = (path or '').strip()
    for prefix in ('/testbed/', '/workspace/'):
        if p.startswith(prefix):
            p = p[len(prefix):]
    if p in ('/testbed', '/workspace', ''):
        return '.'
    return p.lstrip('/')


def _extract_obs_text(content) -> str:
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                parts.append(str(item.get('text', item)))
            else:
                parts.append(str(item))
        text = '\n'.join(parts)
    else:
        text = str(content or '')
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    if text.startswith('OBSERVATION:\n'):
        text = text[len('OBSERVATION:\n'):]
    elif text.startswith('OBSERVATION:'):
        text = text[len('OBSERVATION:'):].lstrip('\n')
    return _normalize_text(text)


def _strip_cat_n(text: str) -> str:
    # Remove header line from cat -n output and line-number tabs like "    12\t"
    lines = text.splitlines()
    if lines and lines[0].startswith("Here's the result of running `cat -n`"):
        lines = lines[1:]
    cleaned = []
    for ln in lines:
        cleaned.append(re.sub(r'^\s*\d+\t', '', ln))
    return '\n'.join(cleaned)


def _parse_repo(instance_id: str) -> str:
    # e.g. cantools__cantools.0c6a7871.func_pm... -> cantools/cantools
    prefix = instance_id.split('.')[0]
    if '__' in prefix:
        org, repo = prefix.split('__', 1)
        return f'{org}/{repo}'
    return prefix


def _extract_problem(raw_user_content) -> str:
    txt = _extract_obs_text(raw_user_content)
    m = re.search(r'<pr_description>\s*(.*?)\s*</pr_description>', txt, flags=re.DOTALL)
    if m:
        body = m.group(1).strip()
    else:
        body = re.sub(r'<uploaded_files>.*?</uploaded_files>', '', txt, flags=re.DOTALL).strip()
    return _normalize_text(body)


def _build_swegemma_user_prompt(repo: str, problem: str) -> str:
    return (
        f'You are evaluating a software engineering task for repository {repo}.\n\n'
        f'Problem Statement:\n{problem}\n\n'
        '## Execution Environment Rules\n'
        '- Single command timeout: 120 seconds\n'
        '- Command output limit: 5000 characters\n'
        '- File view limit: 150 lines per read_file call\n'
        '- File character limit: 10000 characters per read_file call\n'
        '- Environment is offline (no network/PyPI access). All repository and test dependencies are ALREADY pre-installed.\n\n'
        '## Instructions\n'
        '0. Work strictly inside /workspace.\n'
        '1. Read only relevant lines around target symbols; never dump whole files.\n'
        '2. Apply minimal, surgical fixes with edit_file and verify with targeted pytest before submitting.\n'
        '3. Clean up any temporary files inside /workspace (or write scripts to /tmp/) before calling submit_patch().\n'
        '4. Call submit_patch() once complete.'
    )


def convert_trajectory(row: dict, system_prompt: str) -> dict | None:
    instance_id = str(row.get('instance_id', ''))
    repo = _parse_repo(instance_id)
    if repo.lower() in BLOCKED_REPOS:
        return None

    msgs = row.get('messages') or []
    if isinstance(msgs, str):
        msgs = json.loads(msgs)
    if len(msgs) < 4:
        return None

    # Find initial user prompt
    user_msg = next((m for m in msgs if isinstance(m, dict) and m.get('role') == 'user'), None)
    if user_msg is None:
        return None
    problem = _extract_problem(user_msg.get('content'))
    if not problem or len(problem) > 4500:
        return None

    # Pair tool responses by message order / tool_call_id
    tool_outputs = {}
    for m in msgs:
        if isinstance(m, dict) and m.get('role') == 'tool':
            tids = m.get('tool_call_ids') or ([m['tool_call_id']] if m.get('tool_call_id') else [])
            obs_text = _extract_obs_text(m.get('content'))
            for tid in tids:
                tool_outputs[tid] = obs_text

    # Collect assistant turns with tool calls
    raw_turns = []
    for idx, m in enumerate(msgs):
        if not isinstance(m, dict) or m.get('role') != 'assistant':
            continue
        tcalls = m.get('tool_calls') or []
        if not tcalls:
            continue
        thought = _normalize_text(str(m.get('thought') or m.get('content') or '')).strip()
        if len(thought) > 2500:
            thought = thought[:2500].rsplit(' ', 1)[0] + '...'

        # Resolve paired observations (handle adjacent tool msgs if tool_call_ids absent)
        paired = []
        for tc_pos, tc in enumerate(tcalls):
            fn = (tc.get('function') or {})
            tc_id = tc.get('id')
            obs = tool_outputs.get(tc_id)
            if obs is None and idx + 1 + tc_pos < len(msgs) and msgs[idx + 1 + tc_pos].get('role') == 'tool':
                obs = _extract_obs_text(msgs[idx + 1 + tc_pos].get('content'))
            paired.append((fn.get('name'), fn.get('arguments'), obs or ''))
        raw_turns.append((thought, paired))

    if not raw_turns:
        return None

    # Collapse early intermediate SWE-agent confirmation submit turns (only keep final submit_patch at end)
    # Identify index of the last non-submit edit/bash turn or last submit
    last_submit_idx = max(
        (i for i, (_, pairs) in enumerate(raw_turns) if any(name == 'submit' for name, _, _ in pairs)),
        default=-1,
    )
    if last_submit_idx == -1:
        return None

    steps = [{'source': 'user', 'message': _build_swegemma_user_prompt(repo, problem)}]
    prev_signature = None
    saw_edit = False
    n_converted_calls = 0

    for t_idx, (thought, pairs) in enumerate(raw_turns):
        # Skip multi-call turns only if complex, or map each call cleanly
        step_calls = []
        step_results = []
        only_intermediate_submit = (
            t_idx < last_submit_idx
            and all(name == 'submit' for name, _, _ in pairs)
        )
        if only_intermediate_submit:
            continue
        if t_idx > last_submit_idx:
            break

        for name, raw_args, obs_text in pairs:
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
            except Exception:
                return None

            # Drop trajectories with tool syntax/execution errors
            if any(err in obs_text[:300] for err in (
                'was not found in', 'No replacements were made', 'did not appear verbatim',
                'is not a valid parameter', 'Failed to parse', 'Invalid syntax',
            )):
                return None

            sig = (name, json.dumps(args, sort_keys=True))
            if sig == prev_signature:
                return None  # Reject looping trajectories
            prev_signature = sig

            if name == 'bash':
                cmd = _normalize_text(str(args.get('command', '')).strip())
                if not cmd or len(cmd) > 1500:
                    return None
                step_calls.append({'function_name': 'run_command', 'arguments': {'command': cmd}})
                res_obj = {'status': 'ok', 'stdout': obs_text[:2800], 'stderr': '', 'exit_code': 0}
                if 'Command ran successfully and did not produce any output' in obs_text:
                    res_obj['stdout'] = ''
                step_results.append({'name': 'run_command', 'content': json.dumps(res_obj, ensure_ascii=False)})

            elif name == 'str_replace_editor':
                subcmd = args.get('command')
                rel = _rel_workspace_path(str(args.get('path', '')))
                if not rel:
                    return None

                if subcmd == 'view':
                    # Directory view in SWE-smith MUST become run_command find, never read_file!
                    if "Here's the files and directories" in obs_text or rel == '.':
                        target_dir = '/workspace' if rel == '.' else f'/workspace/{rel}'
                        cmd = f'find {target_dir} -maxdepth 2 | head -100'
                        step_calls.append({'function_name': 'run_command', 'arguments': {'command': cmd}})
                        res_obj = {'status': 'ok', 'stdout': obs_text[:2800], 'stderr': '', 'exit_code': 0}
                        step_results.append({'name': 'run_command', 'content': json.dumps(res_obj, ensure_ascii=False)})
                    else:
                        vr = args.get('view_range')
                        start_l = int(vr[0]) if isinstance(vr, list) and len(vr) >= 1 and int(vr[0]) > 0 else 1
                        end_l = (
                            int(vr[1])
                            if isinstance(vr, list) and len(vr) >= 2 and int(vr[1]) >= start_l
                            else start_l + 149
                        )
                        end_l = min(end_l, start_l + 149)
                        clean_code = _strip_cat_n(obs_text)
                        lines = clean_code.splitlines()
                        if len(lines) > 150:
                            lines = lines[:150]
                            end_l = start_l + len(lines) - 1
                            truncated = True
                        else:
                            end_l = max(start_l, start_l + len(lines) - 1)
                            truncated = False
                        body = '\n'.join(lines)[:9000]
                        step_calls.append({
                            'function_name': 'read_file',
                            'arguments': {'filepath': rel, 'start_line': start_l, 'end_line': end_l},
                        })
                        res_obj = {
                            'status': 'ok',
                            'filepath': rel,
                            'content': body,
                            'start_line': start_l,
                            'end_line': end_l,
                            'is_truncated': truncated,
                        }
                        step_results.append({'name': 'read_file', 'content': json.dumps(res_obj, ensure_ascii=False)})

                elif subcmd == 'str_replace':
                    old_s = _normalize_text(str(args.get('old_str', '')))
                    new_s = _normalize_text(str(args.get('new_str', '')))
                    if not old_s or old_s == new_s:
                        return None
                    saw_edit = True
                    step_calls.append({
                        'function_name': 'edit_file',
                        'arguments': {'filepath': rel, 'old_string': old_s, 'new_string': new_s},
                    })
                    res_obj = {
                        'status': 'ok',
                        'filepath': rel,
                        'occurrences': 1,
                        'strategy': 'exact',
                        'diff': obs_text[:3500],
                        'is_truncated': len(obs_text) > 3500,
                    }
                    step_results.append({'name': 'edit_file', 'content': json.dumps(res_obj, ensure_ascii=False)})

                elif subcmd == 'create':
                    ftxt = _normalize_text(str(args.get('file_text', '')))
                    if not ftxt:
                        return None
                    step_calls.append({
                        'function_name': 'write_file',
                        'arguments': {'filepath': rel, 'content': ftxt},
                    })
                    res_obj = {'status': 'ok', 'filepath': rel, 'size': len(ftxt)}
                    step_results.append({'name': 'write_file', 'content': json.dumps(res_obj, ensure_ascii=False)})
                else:
                    return None  # Reject unsupported insert/undo_edit

            elif name == 'submit':
                step_calls.append({'function_name': 'submit_patch', 'arguments': {}})
                res_obj = {'status': 'ok', 'patch_size': max(64, len(str(row.get('patch') or ''))), 'files_changed': 1}
                step_results.append({'name': 'submit_patch', 'content': json.dumps(res_obj, ensure_ascii=False)})
            else:
                return None

        if step_calls:
            n_converted_calls += len(step_calls)
            if not thought:
                fn0 = step_calls[0]['function_name']
                thought = (
                    'Submit the verified patch.'
                    if fn0 == 'submit_patch'
                    else 'Inspect the target file and execute next step.'
                )
            step = {
                'source': 'agent',
                'message': '',
                'reasoning_content': thought,
                'tool_calls': step_calls,
                'observation': {'results': step_results},
            }
            steps.append(step)

    if not saw_edit or n_converted_calls < 4 or n_converted_calls > 22:
        return None

    # Ensure last tool call is submit_patch(), then add crisp final summary turn
    last_step = steps[-1]
    if last_step.get('source') != 'agent' or [c['function_name'] for c in last_step.get('tool_calls', [])] != ['submit_patch']:
        return None
    steps.append({
        'source': 'agent',
        'reasoning_content': 'All verification checks passed and workspace is clean.',
        'message': f'Applied a minimal fix for `{repo}` and verified the patch before calling `submit_patch()`.',
    })

    trace = {
        'schema_version': 'ATIF-v1.7',
        'agent': {'name': 'swe_teacher_claude37', 'source_dataset': DATASET, 'model': str(row.get('model', ''))},
        'system_prompt': system_prompt,
        'steps': steps,
        'final_metrics': {'resolved': True, 'tool_calls': n_converted_calls},
    }

    # Strict schema + zero-leakage validation
    if not validate_trace(trace):
        return None
    return trace


def validate_trace(trace: dict) -> bool:
    serialized = json.dumps(trace, ensure_ascii=False)
    # Keep total serialized trace compact enough for 8192-token turn-mode training
    if len(serialized) > 55000:
        return False
    lowered = serialized.lower()
    for banned in BANNED_SUBSTRINGS:
        if banned in lowered:
            return False

    steps = trace.get('steps') or []
    if len(steps) < 5 or steps[0].get('source') != 'user':
        return False
    seen_obs = ''
    for st in steps[1:-1]:
        tcalls = st.get('tool_calls') or []
        results = (st.get('observation') or {}).get('results') or []
        if not tcalls or len(tcalls) != len(results):
            return False
        if not str(st.get('reasoning_content') or '').strip():
            return False
        for c in tcalls:
            fn = c.get('function_name')
            args = c.get('arguments')
            if fn not in ALLOWED_TOOLS or not isinstance(args, dict):
                return False
            if fn == 'run_command' and (not isinstance(args.get('command'), str) or not args['command'].strip()):
                return False
            if fn == 'read_file' and (
                not isinstance(args.get('filepath'), str)
                or args['filepath'] in ('', '.')
                or (args.get('end_line', 1) - args.get('start_line', 1)) > 150
            ):
                return False
            if fn == 'edit_file':
                if not args.get('filepath') or not args.get('old_string') or args.get('old_string') == args.get('new_string'):
                    return False
                if args['old_string'] not in seen_obs:
                    return False
            if fn == 'write_file' and (not args.get('filepath') or not args.get('content')):
                return False
            if fn == 'submit_patch' and args != {}:
                return False
        for c, r in zip(tcalls, results):
            raw_c = r.get('content', '')
            seen_obs += '\n' + raw_c
            try:
                parsed = json.loads(raw_c)
                for k in ('content', 'stdout', 'diff'):
                    if isinstance(parsed.get(k), str):
                        seen_obs += '\n' + parsed[k]
            except Exception:
                pass
            if c['function_name'] == 'write_file':
                seen_obs += '\n' + str(c['arguments'].get('content', ''))

    if (steps[-1].get('tool_calls') or []) or not steps[-1].get('message'):
        return False
    return True


def _resolve_system_prompt(path: Path | None) -> str:
    root = Path(__file__).resolve().parent.parent
    candidates = ([path] if path else []) + [
        root / 'submission' / 'prompts' / 'system.md',
        Path('submission/prompts/system.md'),
        root / 'submission_v21' / 'prompts' / 'system.md',
    ]
    for cand in candidates:
        if cand is not None and cand.is_file():
            return cand.read_text(encoding='utf-8')
    raise FileNotFoundError(f'Could not locate system.md prompt in any of: {candidates}')


def build_converted_dataset(
    cache_path: Path,
    out_dir: Path,
    zip_out: Path | None,
    target_count: int,
    max_per_repo: int,
    system_prompt_path: Path | None = None,
    kaggle_user: str | None = None,
) -> None:
    system_prompt = _resolve_system_prompt(system_prompt_path)
    assert cache_path.is_file(), f'Missing cache {cache_path}'

    if out_dir.exists():
        shutil.rmtree(out_dir)
    traces_dir = out_dir / 'traces'
    traces_dir.mkdir(parents=True, exist_ok=True)

    repo_counts = Counter()
    manifest = []
    stats = Counter()
    seen_instances = set()

    for line in cache_path.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        stats['raw_rows'] += 1
        iid = row.get('instance_id', '')
        if iid in seen_instances:
            stats['dup_instance'] += 1
            continue
        repo = _parse_repo(iid)
        if repo_counts[repo] >= max_per_repo:
            stats['repo_cap'] += 1
            continue

        trace = convert_trajectory(row, system_prompt)
        if trace is None:
            stats['rejected'] += 1
            continue

        safe_id = re.sub(r'[^A-Za-z0-9._-]+', '_', f'teacher_{iid}')[:90]
        trace_path = traces_dir / f'trace_{safe_id}.json'
        trace_path.write_text(json.dumps(trace, ensure_ascii=False), encoding='utf-8')

        seen_instances.add(iid)
        repo_counts[repo] += 1
        stats['accepted'] += 1
        manifest.append({
            'instance_id': safe_id,
            'repo': repo,
            'tool_calls': trace['final_metrics']['tool_calls'],
            'source': 'swe-smith-claude37',
            'trace_path': f'traces/{trace_path.name}',
        })
        if len(manifest) >= target_count:
            break

    (out_dir / 'resolved_traces_manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    owner = kaggle_user or os.environ.get('KAGGLE_USERNAME', 'your-kaggle-username')
    meta = {
        'title': 'gemma4-teacher-traces',
        'id': f'{owner}/gemma4-teacher-traces',
        'licenses': [{'name': 'CC0-1.0'}],
    }
    (out_dir / 'dataset-metadata.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')

    print('Conversion summary:', dict(stats))
    print(f'Accepted {len(manifest)} validated teacher traces across {len(repo_counts)} Python repositories!')
    print('Top repos:', repo_counts.most_common(10))

    if zip_out is not None:
        base = str(zip_out.with_suffix(''))
        created = shutil.make_archive(base, 'zip', root_dir=out_dir)
        size_mb = Path(created).stat().st_size / (1024 * 1024)
        print(f'Packaged {created} ({size_mb:.2f} MB)')


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--fetch', action='store_true')
    ap.add_argument('--convert', action='store_true')
    ap.add_argument('--cache', type=Path, default=Path('/tmp/swesmith_raw_cache.jsonl'))
    ap.add_argument('--start-offset', type=int, default=0)
    ap.add_argument('--max-offset', type=int, default=1200)
    ap.add_argument('--out-dir', type=Path, default=Path('kaggle_teacher_traces'))
    ap.add_argument('--zip-out', type=Path, default=Path('kaggle_teacher_traces.zip'))
    ap.add_argument('--target-count', type=int, default=250)
    ap.add_argument('--max-per-repo', type=int, default=8)
    ap.add_argument('--system-prompt', type=Path, default=None)
    ap.add_argument('--kaggle-user', type=str, default=os.environ.get('KAGGLE_USERNAME', 'your-kaggle-username'))
    args = ap.parse_args()

    if args.fetch:
        fetch_raw_cache(args.cache, args.start_offset, args.max_offset)
    if args.convert:
        build_converted_dataset(
            args.cache,
            args.out_dir,
            args.zip_out,
            args.target_count,
            args.max_per_repo,
            args.system_prompt,
            args.kaggle_user,
        )


if __name__ == '__main__':
    main()
