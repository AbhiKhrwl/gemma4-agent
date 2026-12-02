"""
Kaggle 4x L4 Wave 2B: Multi-GPU QLoRA SFT Trainer for Gemma 4 31B SWE Agent.

Works 100% OFFLINE inside a Kaggle `GPU L4 x4` competition notebook (`Internet: OFF`!).
Single Python process with `device_map='balanced'` — DO NOT use torchrun/DDP.

Upgrades for offline Kaggle L4x4, zero-OOM, fast convergence (<2.5h), and full edit/submit coverage:
  1. Auto-discovers attached Kaggle Model `google/gemma-4` -> `Transformers` -> `gemma-4-31b-it`
     under `/kaggle/input` and quantizes cleanly to 4-bit NF4 on load via `low_cpu_mem_usage=True`
     (zero internet needed, skips `embed_tokens`/`lm_head`/`vision_tower`/`audio_tower`).
  2. Multi-Turn Full-Trajectory SFT + smart history compaction (`MAX_SEQ_LENGTH=14336`):
     Trains all assistant turns of a resolved trace in a single causal pass (~8x faster than
     turn-mode and keeps ~99% of `edit_file` + `submit_patch` end-turns that 8192 would drop).
  3. Discovers BOTH native swegemma resolved traces (upsampled 3x) AND Nov 2026 frontier
     teacher traces (`kaggle_offline_train_kit.zip` or `kaggle_teacher_traces.zip`).
  4. Memory-safe 4x L4 stack:
     - Skips `prepare_model_for_kbit_training`'s blind fp32 cast (`Gemma4RMSNorm` casts inside
       forward), saving ~4-6 GiB on GPU 0.
     - Chunked SDPA hook for `head_dim=512` global attention + sliced `sliding_window=1024`,
       avoiding `O(L^2)` 13-26 GiB math-SDPA OOMs on `4x L4`.
     - `MemorySafeTrainer` computes `lm_head` + softcapping + CE strictly on supervised
       (`labels != -100`) tokens in 512-token chunks (<1.2 GiB vs ~21 GiB unmasked logits).
     - 1-step longest-sample preflight backward test before epoch 1 + 210m wall-clock guard.
  5. Exports verified BF16 LoRA adapters at `alpha=8` (`0.5x`) and `alpha=16`.
"""

import base64
import gc
import hashlib
import json
import math
import os
import random
import re
import shutil
import socket
import time
import traceback
import zlib
from pathlib import Path

os.environ.setdefault('USE_HUB_KERNELS', 'NO')

import torch
import torch.nn.functional as F
import torch.utils.checkpoint
from peft import LoraConfig, get_peft_model
from safetensors import safe_open
from safetensors.torch import save_file
from transformers import (
    AutoModelForImageTextToText,
    AutoProcessor,
    BitsAndBytesConfig,
    Trainer,
    TrainerCallback,
    TrainingArguments,
)
from transformers.modeling_utils import ALL_ATTENTION_FUNCTIONS

# --- CONFIGURATION ---
INCLUDE_TEACHER_TRACES = True   # Set False to train ONLY on native Kaggle traces
NATIVE_OVERSAMPLE = 3           # Keep native swegemma domain + graph tools strongly weighted (~30% mix)
MAX_TEACHER_TRACES = 180        # Include all DeepSeek-Max native + DeepSeek-V4.1 + GLM-5.1
MAX_TOTAL_SAMPLES = 400         # Full trajectories cap after oversampling

MODEL_ID_ONLINE_FALLBACK = os.environ.get('BASE_TRAIN_MODEL', '')
OUTPUT_DIR = Path('/kaggle/working/qlora_ckpt')
EXPORT_ALPHA8_DIR = Path('/kaggle/working/exported_adapters_alpha8/main_lora')
EXPORT_ALPHA16_DIR = Path('/kaggle/working/exported_adapters_alpha16/main_lora')

MAX_SEQ_LENGTH = 14336       # Fits 100% of compacted frontier traces + >98% edit/submit turns
MAX_COMPACT_CHARS = 43500    # Initial target char budget before tokenization check
MAX_TRACE_STEPS = 50
LORA_R = 16
LORA_ALPHA_TRAIN = 16
LORA_DROPOUT = 0.05
EPOCHS = 3
LR = 6e-5
GRAD_ACCUM = 4
WARMUP_STEPS = 12
MAX_TRAIN_MINUTES = 210      # Hard 3.5h safety stop so Step 3 export always finishes

# Exact 9 tools exposed by swegemma.tools (HARNESS_README Section 6)
SWEGEMMA_TOOLS = [
    {'type': 'function', 'function': {'name': 'run_command', 'description': 'Execute a bash command inside /workspace.', 'parameters': {'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']}}},
    {'type': 'function', 'function': {'name': 'submit_patch', 'description': 'Submit git diff from /workspace.', 'parameters': {'type': 'object', 'properties': {}}}},
    {'type': 'function', 'function': {'name': 'get_status', 'description': 'Return remaining budget and patch status.', 'parameters': {'type': 'object', 'properties': {}}}},
    {'type': 'function', 'function': {'name': 'read_file', 'description': 'Read file lines from /workspace.', 'parameters': {'type': 'object', 'properties': {'filepath': {'type': 'string'}, 'start_line': {'type': 'integer'}, 'end_line': {'type': 'integer'}}, 'required': ['filepath']}}},
    {'type': 'function', 'function': {'name': 'edit_file', 'description': 'Replace old_string with new_string in /workspace file.', 'parameters': {'type': 'object', 'properties': {'filepath': {'type': 'string'}, 'old_string': {'type': 'string'}, 'new_string': {'type': 'string'}, 'allow_multiple': {'type': 'boolean'}}, 'required': ['filepath', 'old_string', 'new_string']}}},
    {'type': 'function', 'function': {'name': 'write_file', 'description': 'Create or overwrite a file in /workspace.', 'parameters': {'type': 'object', 'properties': {'filepath': {'type': 'string'}, 'content': {'type': 'string'}}, 'required': ['filepath', 'content']}}},
    {'type': 'function', 'function': {'name': 'get_code_neighbors', 'description': 'Find graph neighbors of a symbol.', 'parameters': {'type': 'object', 'properties': {'node': {'type': 'string'}, 'edge_type': {'type': 'string'}, 'max_neighbors': {'type': 'integer'}}, 'required': ['node']}}},
    {'type': 'function', 'function': {'name': 'search_similar_code', 'description': 'Find semantically similar code nodes.', 'parameters': {'type': 'object', 'properties': {'query': {'type': 'string'}, 'k': {'type': 'integer'}}, 'required': ['query']}}},
    {'type': 'function', 'function': {'name': 'get_code_subgraph', 'description': 'Extract induced subgraph for symbols.', 'parameters': {'type': 'object', 'properties': {'nodes': {'type': 'array', 'items': {'type': 'string'}}}, 'required': ['nodes']}}},
]


def _extract_tool_calls(step: dict) -> list[dict]:
    raw_calls = step.get('tool_calls') or []
    calls = []
    for c in raw_calls:
        if not isinstance(c, dict):
            continue
        fn_name = c.get('function_name') or c.get('name') or (c.get('function') or {}).get('name')
        args = c.get('arguments') if 'arguments' in c else (c.get('function') or {}).get('arguments', {})
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except Exception:
                args = {'raw': args}
        if fn_name:
            calls.append({'type': 'function', 'function': {'name': fn_name, 'arguments': args or {}}})
    return calls


def trace_to_messages(trace_obj: dict) -> list[dict]:
    """Convert ADK / ATIF v1.7 SessionTrace JSON into HF Gemma-4 multi-turn messages."""
    steps = trace_obj.get('steps') or trace_obj.get('trajectory') or trace_obj.get('events') or []
    msgs = []
    if not steps:
        return msgs

    sys_msg = trace_obj.get('system_prompt') or trace_obj.get('instruction')
    if sys_msg:
        msgs.append({'role': 'system', 'content': str(sys_msg)})

    for st in steps:
        if not isinstance(st, dict):
            continue
        src = (st.get('source') or st.get('role') or '').lower()
        msg_text = st.get('message') if 'message' in st else st.get('content', '')
        if isinstance(msg_text, list):
            msg_text = '\n'.join(str(x.get('text', x)) if isinstance(x, dict) else str(x) for x in msg_text)
        msg_text = '' if msg_text is None else str(msg_text)

        if src == 'system':
            if not any(m['role'] == 'system' for m in msgs):
                msgs.append({'role': 'system', 'content': msg_text})
        elif src == 'user':
            # Skip synthetic harness continuation nudges so only genuine user task prompts remain
            if msg_text.strip() and 'Please continue your work using the available tools' not in msg_text:
                msgs.append({'role': 'user', 'content': msg_text})
        elif src in ('agent', 'assistant', 'model'):
            reasoning = st.get('reasoning_content') or st.get('thinking') or st.get('reasoning') or ''
            tcalls = _extract_tool_calls(st)
            a_msg = {'role': 'assistant', 'content': msg_text if not tcalls else ''}
            if str(reasoning).strip():
                a_msg['reasoning_content'] = str(reasoning).strip()
            if tcalls:
                a_msg['tool_calls'] = tcalls
            msgs.append(a_msg)

            obs = st.get('observation') or {}
            results = obs.get('results') or st.get('tool_responses') or []
            for idx, r in enumerate(results):
                r_name = (
                    (r.get('name') if isinstance(r, dict) else None)
                    or (tcalls[idx]['function']['name'] if idx < len(tcalls) else 'tool')
                )
                r_content = r.get('content', r) if isinstance(r, dict) else r
                if not isinstance(r_content, str):
                    r_content = json.dumps(r_content, ensure_ascii=False)
                if len(r_content) > 10500:
                    try:
                        parsed_rc = json.loads(r_content)
                        if isinstance(parsed_rc, dict):
                            for tk in ('content', 'stdout', 'diff'):
                                if isinstance(parsed_rc.get(tk), str) and len(parsed_rc[tk]) > 5000:
                                    parsed_rc[tk] = parsed_rc[tk][:5000] + '\n...[truncated]'
                            r_content = json.dumps(parsed_rc, ensure_ascii=False)
                    except Exception:
                        r_content = r_content[:10500]
                msgs.append({'role': 'tool', 'name': r_name, 'content': r_content})
    return msgs


def _shrink_tool_msg(msg: dict, keep_n: int) -> None:
    content = msg.get('content', '')
    if len(content) <= keep_n + 60:
        return
    try:
        obj = json.loads(content)
        if isinstance(obj, dict):
            for k in ('content', 'stdout', 'stderr', 'diff'):
                if isinstance(obj.get(k), str) and len(obj[k]) > keep_n:
                    obj[k] = obj[k][:keep_n] + '\n...[compacted]'
            msg['content'] = json.dumps(obj, ensure_ascii=False)
            return
    except Exception:
        pass
    msg['content'] = content[:keep_n]


def smart_compact_messages(msgs: list[dict], max_chars: int = MAX_COMPACT_CHARS) -> list[dict]:
    """
    Compact stale earlier tool outputs progressively so full trajectories fit inside MAX_SEQ_LENGTH
    while keeping all read_file contents for edited files and recent turns intact whenever possible.
    """
    edited_files = set()
    for m in msgs:
        for tc in (m.get('tool_calls') or []):
            fn = (tc.get('function') or {}).get('name')
            args = (tc.get('function') or {}).get('arguments') or {}
            if fn == 'edit_file' and isinstance(args, dict) and args.get('filepath'):
                edited_files.add(str(args['filepath']).lstrip('/'))

    def approx_chars(ms: list[dict]) -> int:
        return 3500 + sum(
            len(str(m.get('content', '')))
            + len(str(m.get('reasoning_content', '')))
            + len(json.dumps(m.get('tool_calls', [])))
            + 60
            for m in ms
        )

    out = [dict(m) for m in msgs]
    if approx_chars(out) <= max_chars:
        return out

    n = len(out)
    # Progressive compaction schedule: protect edited reads first, only shrink them in late fallback passes
    passes = [
        (900, None, 6),
        (600, 1800, 6),
        (400, 600, 3),
        (250, 350, 2),
    ]
    for lim_non_ed, lim_ed, tail_keep in passes:
        for i, m in enumerate(out):
            if m.get('role') != 'tool' or i >= n - tail_keep:
                continue
            is_ed = False
            if m.get('name') == 'read_file':
                try:
                    fp = str(json.loads(m['content']).get('filepath', '')).lstrip('/')
                    is_ed = any(ef in fp or fp in ef for ef in edited_files)
                except Exception:
                    pass
            if lim_ed is None:
                if not is_ed:
                    _shrink_tool_msg(m, lim_non_ed)
            else:
                _shrink_tool_msg(m, lim_ed if is_ed else lim_non_ed)
            if approx_chars(out) <= max_chars:
                return out
    return out


def discover_all_trace_files() -> tuple[list[Path], list[Path]]:
    """Find all native and teacher trace_*.json files across /kaggle/working and /kaggle/input."""
    native_files, teacher_files = [], []
    seen_paths = set()
    dir_manifests = {}

    for root in (Path('/kaggle/working'), Path('/kaggle/input')):
        if not root.exists():
            continue
        for tf in sorted(root.rglob('trace_*.json')):
            resolved_p = tf.resolve()
            if resolved_p in seen_paths:
                continue
            seen_paths.add(resolved_p)

            allowed_ids = None
            for cand_dir in (tf.parent, tf.parent.parent, tf.parent.parent.parent):
                mp = cand_dir / 'resolved_traces_manifest.json'
                if mp not in dir_manifests and mp.is_file():
                    try:
                        dir_manifests[mp] = {item['instance_id'] for item in json.loads(mp.read_text(encoding='utf-8'))}
                    except Exception:
                        dir_manifests[mp] = None
                if mp in dir_manifests:
                    allowed_ids = dir_manifests[mp]
                    break

            iid = tf.stem.replace('trace_', '', 1)
            if allowed_ids is not None and iid not in allowed_ids:
                continue

            if tf.name.startswith('trace_teacher_'):
                teacher_files.append(tf)
            else:
                native_files.append(tf)

    if not native_files and not teacher_files:
        raise FileNotFoundError('Could not find any trace_*.json files under /kaggle/working or /kaggle/input')
    print(f'Discovered trace files -> native: {len(native_files)}, teacher: {len(teacher_files)}')
    return native_files, teacher_files


def _find_common_prefix_len(a: list[int], b: list[int]) -> int:
    limit = min(len(a), len(b))
    idx = 0
    while idx < limit and a[idx] == b[idx]:
        idx += 1
    return idx


def _build_multiturn_sample(processor, msgs: list[dict]) -> dict | None:
    """
    Build a single full-trajectory training sample where ALL valid assistant turns are
    supervised simultaneously and system/user/tool/error turns are masked with -100.
    """
    if not any(m.get('role') == 'user' for m in msgs):
        return None

    # Compact progressively until tokenized full_ids fits inside MAX_SEQ_LENGTH
    char_budget = MAX_COMPACT_CHARS
    work_msgs = smart_compact_messages(msgs, max_chars=char_budget)
    full_text = ''
    full_ids: list[int] = []
    for _ in range(4):
        full_text = processor.tokenizer.apply_chat_template(
            work_msgs,
            tools=SWEGEMMA_TOOLS,
            add_generation_prompt=False,
            enable_thinking=True,
            preserve_thinking=True,
            tokenize=False,
        )
        full_ids = processor.tokenizer(full_text, add_special_tokens=False)['input_ids']
        if len(full_ids) <= MAX_SEQ_LENGTH:
            break
        char_budget = int(char_budget * 0.78)
        work_msgs = smart_compact_messages(work_msgs, max_chars=char_budget)

    # Last-resort prefix trim if an unusually dense repo trace still exceeds MAX_SEQ_LENGTH
    while len(full_ids) > MAX_SEQ_LENGTH and len(work_msgs) > 4:
        work_msgs = work_msgs[:-2]
        full_text = processor.tokenizer.apply_chat_template(
            work_msgs,
            tools=SWEGEMMA_TOOLS,
            add_generation_prompt=False,
            enable_thinking=True,
            preserve_thinking=True,
            tokenize=False,
        )
        full_ids = processor.tokenizer(full_text, add_special_tokens=False)['input_ids']

    if not full_ids or len(full_ids) > MAX_SEQ_LENGTH:
        return None

    labels = [-100] * len(full_ids)
    has_seen_user = False
    sup_turns = 0

    for i, m in enumerate(work_msgs):
        if m.get('role') == 'user':
            has_seen_user = True
            continue
        if m.get('role') != 'assistant' or not has_seen_user:
            continue

        # Skip assistant turn if harness rejected it immediately with tool/validation error
        if (
            i + 1 < len(work_msgs)
            and work_msgs[i + 1].get('role') == 'tool'
            and any(err in work_msgs[i + 1].get('content', '') for err in ('FileReadError', 'BudgetExceeded', 'ValidationError'))
        ):
            continue

        prefix = work_msgs[:i]
        full_i = work_msgs[: i + 1]
        prompt_text = processor.tokenizer.apply_chat_template(
            prefix,
            tools=SWEGEMMA_TOOLS,
            add_generation_prompt=(prefix[-1]['role'] == 'user'),
            enable_thinking=True,
            preserve_thinking=True,
            tokenize=False,
        )
        if not full_text.startswith(prompt_text):
            prompt_text_alt = processor.tokenizer.apply_chat_template(
                prefix,
                tools=SWEGEMMA_TOOLS,
                add_generation_prompt=False,
                enable_thinking=True,
                preserve_thinking=True,
                tokenize=False,
            )
            if full_text.startswith(prompt_text_alt):
                prompt_text = prompt_text_alt
            else:
                continue

        end_text = processor.tokenizer.apply_chat_template(
            full_i,
            tools=SWEGEMMA_TOOLS,
            add_generation_prompt=False,
            enable_thinking=True,
            preserve_thinking=True,
            tokenize=False,
        )
        # Gemma 4 template appends '<|tool_response>' after unresponded tool calls; do not supervise that tag
        if end_text.endswith('<|tool_response>'):
            end_text = end_text[: -len('<|tool_response>')]
        if not full_text.startswith(end_text):
            continue

        prompt_ids = processor.tokenizer(prompt_text, add_special_tokens=False)['input_ids']
        end_ids = processor.tokenizer(end_text, add_special_tokens=False)['input_ids']
        start_tok = _find_common_prefix_len(prompt_ids, full_ids)
        end_tok = _find_common_prefix_len(end_ids, full_ids)
        if end_tok > start_tok:
            labels[start_tok:end_tok] = full_ids[start_tok:end_tok]
            sup_turns += 1

    if sup_turns == 0 or not any(x != -100 for x in labels[:-1]):
        return None

    return {
        'input_ids': full_ids,
        'attention_mask': [1] * len(full_ids),
        'labels': labels,
    }


def _extract_samples_from_files(processor, files: list[Path], label: str) -> list[dict]:
    out = []
    skipped = 0
    for tf in files:
        raw = json.loads(tf.read_text(encoding='utf-8'))
        fm = raw.get('final_metrics') or {}
        if raw.get('resolved') is False or fm.get('resolved') is False:
            continue
        msgs = trace_to_messages(raw)
        if not msgs or len(msgs) > MAX_TRACE_STEPS * 2:
            skipped += 1
            continue
        sample = _build_multiturn_sample(processor, msgs)
        if sample is None:
            skipped += 1
        else:
            out.append(sample)
    avg_len = int(sum(len(s['input_ids']) for s in out) / max(1, len(out)))
    print(f'[{label}] {len(files)} traces -> {len(out)} full-trajectory samples (skipped={skipped}, avg_tokens={avg_len})')
    return out


def load_multiturn_samples(processor) -> list[dict]:
    """Build balanced hybrid full-trajectory samples (Native swegemma + Teacher frontier)."""
    native_files, teacher_files = discover_all_trace_files()
    rng = random.Random(42)

    native_samples = _extract_samples_from_files(processor, native_files, 'Native') if native_files else []
    balanced_native = native_samples * (NATIVE_OVERSAMPLE if native_samples else 1)

    teacher_samples = []
    if INCLUDE_TEACHER_TRACES and teacher_files:
        comp_native = [p for p in teacher_files if p.name.startswith('trace_teacher_dsm')]
        general_teacher = [p for p in teacher_files if not p.name.startswith('trace_teacher_dsm')]
        rng.shuffle(general_teacher)
        chosen_teacher = (comp_native + general_teacher)[:MAX_TEACHER_TRACES]
        teacher_samples = _extract_samples_from_files(processor, chosen_teacher, 'Teacher')

    if not balanced_native and not teacher_samples:
        raise RuntimeError('Parsed 0 valid samples from both Native and Teacher sources!')

    remaining_budget = max(0, MAX_TOTAL_SAMPLES - len(balanced_native))
    if len(teacher_samples) > remaining_budget and balanced_native:
        rng.shuffle(teacher_samples)
        teacher_samples = teacher_samples[:remaining_budget]

    samples = balanced_native + teacher_samples
    rng.shuffle(samples)

    sup_toks = sum(sum(1 for x in s['labels'] if x != -100) for s in samples)
    tot_toks = sum(len(s['input_ids']) for s in samples)
    print(
        f'FINAL HYBRID TRAIN SET: {len(samples)} trajectories '
        f'(native_weighted={len(balanced_native)}, teacher={len(teacher_samples)}, '
        f'total_tokens={tot_toks:,}, supervised_tokens={sup_toks:,})'
    )

    s0 = samples[0]
    sup_ids = [tok for tok, lbl in zip(s0['input_ids'], s0['labels']) if lbl != -100]
    print('--- Sample[0] supervised assistant tokens preview ---')
    print(processor.tokenizer.decode(sup_ids[:300], skip_special_tokens=False)[:500])
    print('----------------------------------------------------')

    # Fail fast (~12s) before 9-min model load if chat template drops thinking or tool calls
    has_thought_sup = False
    has_tool_sup = False
    for s in samples[:20]:
        dec = processor.tokenizer.decode(
            [tok for tok, lbl in zip(s['input_ids'], s['labels']) if lbl != -100],
            skip_special_tokens=False,
        )
        if '<|channel>thought' in dec:
            has_thought_sup = True
        if '<|tool_call>' in dec:
            has_tool_sup = True
        if has_thought_sup and has_tool_sup:
            break
    if not (has_thought_sup and has_tool_sup):
        raise RuntimeError(
            f'Supervised tokens failed template integrity check: thought={has_thought_sup}, tool_call={has_tool_sup}'
        )
    return samples


class PadDataCollator:
    def __init__(self, pad_id: int):
        self.pad_id = pad_id

    def __call__(self, features: list[dict]) -> dict[str, torch.Tensor]:
        max_len = max(len(f['input_ids']) for f in features)
        batch_ids, batch_mask, batch_labels = [], [], []
        for f in features:
            pad_n = max_len - len(f['input_ids'])
            batch_ids.append(f['input_ids'] + [self.pad_id] * pad_n)
            batch_mask.append(f['attention_mask'] + [0] * pad_n)
            batch_labels.append(f['labels'] + [-100] * pad_n)
        return {
            'input_ids': torch.tensor(batch_ids, dtype=torch.long),
            'attention_mask': torch.tensor(batch_mask, dtype=torch.long),
            'labels': torch.tensor(batch_labels, dtype=torch.long),
        }


def install_chunked_sdpa_hook() -> None:
    """
    Replace transformers 'sdpa' interface with a query-chunked version for Gemma 4 31B long context:
      - Sliding window (50/60 layers): slices K/V strictly to [max(0, s-window-1):e] AND checkpoints
        each 512-query chunk during training so `repeat_interleave` & SDPA intermediates stay O(chunk).
      - Global attention (10/60 layers, head_dim=512 where PyTorch Flash/Efficient fall back to O(L^2) math):
        checkpoints 512-query blocks cleanly so peak attention VRAM drops from ~20 GiB -> <0.6 GiB.
    """
    current_sdpa = ALL_ATTENTION_FUNCTIONS['sdpa']
    if getattr(current_sdpa, '_is_gemma4_chunked', False):
        print('Gemma4 O(L) chunked SDPA hook already installed.')
        return
    orig_sdpa = current_sdpa

    def chunked_sdpa_forward(
        module,
        query: torch.Tensor,
        key: torch.Tensor,
        value: torch.Tensor,
        attention_mask: torch.Tensor | None,
        dropout: float = 0.0,
        scaling: float | None = None,
        is_causal: bool | None = None,
        sliding_window: int | None = None,
        **kwargs,
    ):
        q_len = query.shape[2]
        if query.shape[0] != 1 or q_len <= 512 or kwargs.get('position_bias') is not None:
            return orig_sdpa(
                module,
                query,
                key,
                value,
                attention_mask,
                dropout=dropout,
                scaling=scaling,
                is_causal=is_causal,
                **kwargs,
            )

        chunk_q = 512
        if key.device != query.device:
            key = key.to(query.device)
        if value.device != query.device:
            value = value.to(query.device)
        n_rep = max(1, query.shape[1] // key.shape[1])
        use_ckpt = torch.is_grad_enabled() and q_len > 1024
        preserve_rng = bool(dropout and dropout > 0.0)

        if sliding_window is not None:
            win = int(sliding_window)

            def _sliding_chunk(q_c, k_c, v_c, m_c):
                if n_rep > 1:
                    k_c = k_c.repeat_interleave(n_rep, dim=1)
                    v_c = v_c.repeat_interleave(n_rep, dim=1)
                return F.scaled_dot_product_attention(
                    q_c, k_c, v_c, attn_mask=m_c, dropout_p=dropout, scale=scaling, is_causal=False
                )

            chunks = []
            for s in range(0, q_len, chunk_q):
                e = min(s + chunk_q, q_len)
                ks = max(0, s - win - 1)
                q_c = query[:, :, s:e, :]
                k_c = key[:, :, ks:e, :]
                v_c = value[:, :, ks:e, :]
                if attention_mask is not None:
                    m_c = attention_mask[:, :, s:e, ks:e]
                    if m_c.device != query.device:
                        m_c = m_c.to(query.device)
                else:
                    qp = torch.arange(s, e, device=query.device)[:, None]
                    kp = torch.arange(ks, e, device=query.device)[None, :]
                    m_c = ((qp >= kp) & ((qp - kp) < win))[None, None, :, :]
                if use_ckpt:
                    out_c = torch.utils.checkpoint.checkpoint(
                        _sliding_chunk, q_c, k_c, v_c, m_c, use_reentrant=False, preserve_rng_state=preserve_rng
                    )
                else:
                    out_c = _sliding_chunk(q_c, k_c, v_c, m_c)
                chunks.append(out_c)
            attn_out = torch.cat(chunks, dim=2)
        else:
            def _full_chunk(q_c, k_c, v_c, m_c):
                with torch.amp.autocast('cuda', enabled=False):
                    q_b = q_c.to(torch.bfloat16)
                    k_b = k_c.to(torch.bfloat16)
                    v_b = v_c.to(torch.bfloat16)
                    if n_rep > 1:
                        k_b = k_b.repeat_interleave(n_rep, dim=1)
                        v_b = v_b.repeat_interleave(n_rep, dim=1)
                    return F.scaled_dot_product_attention(
                        q_b, k_b, v_b, attn_mask=m_c, dropout_p=dropout, scale=scaling, is_causal=False
                    )

            chunks = []
            for s in range(0, q_len, chunk_q):
                e = min(s + chunk_q, q_len)
                q_c = query[:, :, s:e, :]
                k_c = key[:, :, :e, :]
                v_c = value[:, :, :e, :]
                if attention_mask is not None:
                    m_c = attention_mask[:, :, s:e, :e]
                    if m_c.device != query.device:
                        m_c = m_c.to(query.device)
                else:
                    m_c = torch.ones((1, 1, e - s, e), dtype=torch.bool, device=query.device).tril(diagonal=s)
                if use_ckpt:
                    out_c = torch.utils.checkpoint.checkpoint(
                        _full_chunk, q_c, k_c, v_c, m_c, use_reentrant=False, preserve_rng_state=preserve_rng
                    )
                else:
                    out_c = _full_chunk(q_c, k_c, v_c, m_c)
                chunks.append(out_c)
            attn_out = torch.cat(chunks, dim=2)

        return attn_out.transpose(1, 2).contiguous(), None

    chunked_sdpa_forward._is_gemma4_chunked = True
    ALL_ATTENTION_FUNCTIONS['sdpa'] = chunked_sdpa_forward
    type(ALL_ATTENTION_FUNCTIONS).register('sdpa', chunked_sdpa_forward)
    print('Installed Gemma4 O(L) chunked SDPA attention hook.')


def install_chunked_mlp_hook(chunk_size: int = 1024) -> None:
    """
    Chunk `Gemma4TextMLP.forward` along sequence dim inside lightweight checkpoints (`1024` tokens/slice)
    so 21,504-wide gate/up/act intermediates drop from ~2.3 GiB (`570 MiB x 4`) -> ~0.17 GiB during recompute.
    """
    from transformers.models.gemma4.modeling_gemma4 import Gemma4TextMLP

    orig_mlp_forward = Gemma4TextMLP.forward
    if getattr(orig_mlp_forward, '_is_gemma4_chunked', False):
        print('Gemma4 O(L) chunked MLP hook already installed.')
        return

    def chunked_mlp_forward(self, x: torch.Tensor) -> torch.Tensor:
        if x.dim() != 3 or x.shape[1] <= chunk_size:
            return orig_mlp_forward(self, x)

        def _mlp_chunk(xc: torch.Tensor) -> torch.Tensor:
            return orig_mlp_forward(self, xc)

        seq_len = x.shape[1]
        use_ckpt = torch.is_grad_enabled()
        chunks = []
        for s in range(0, seq_len, chunk_size):
            e = min(s + chunk_size, seq_len)
            xc = x[:, s:e, :]
            if use_ckpt:
                out_c = torch.utils.checkpoint.checkpoint(
                    _mlp_chunk, xc, use_reentrant=False, preserve_rng_state=False
                )
            else:
                out_c = orig_mlp_forward(self, xc)
            chunks.append(out_c)
        return torch.cat(chunks, dim=1)

    chunked_mlp_forward._is_gemma4_chunked = True
    Gemma4TextMLP.forward = chunked_mlp_forward
    print(f'Installed Gemma4 O(L) chunked MLP hook (chunk={chunk_size}).')


class MemorySafeTrainer(Trainer):
    """Computes LM head + final_logit_softcapping + cross-entropy ONLY on supervised tokens in 512-token chunks."""

    def compute_loss(self, model, inputs, return_outputs=False, num_items_in_batch=None):
        labels = inputs['labels']
        assert labels.shape[0] == 1, f'Expected per_device_train_batch_size=1, got {labels.shape[0]}'

        base = model.get_base_model() if hasattr(model, 'get_base_model') else model
        raw_mask = inputs['attention_mask']
        attn_arg = (
            {'full_attention': None, 'sliding_attention': None}
            if bool((raw_mask == 1).all().item())
            else raw_mask
        )
        outputs = base.model(
            input_ids=inputs['input_ids'],
            attention_mask=attn_arg,
            use_cache=False,
            return_dict=True,
        )
        hidden = outputs.last_hidden_state[:, :-1, :]
        shift_labels = labels[:, 1:]
        mask = (shift_labels != -100).to(hidden.device)
        sel_hidden = hidden[mask]
        sel_targets = shift_labels.to(hidden.device)[mask]

        k_total = sel_targets.numel()
        if k_total == 0:
            raise RuntimeError('Encountered sample with 0 supervised target tokens!')

        softcap = getattr(base.config.get_text_config(), 'final_logit_softcapping', None)
        lm_head_dev = next(base.lm_head.parameters()).device
        total_loss = sel_hidden.new_zeros((), dtype=torch.float32)

        for s in range(0, k_total, 512):
            e = min(s + 512, k_total)
            logits_c = base.lm_head(sel_hidden[s:e].to(lm_head_dev))
            if softcap is not None:
                logits_c = torch.tanh(logits_c / softcap) * softcap
            loss_c = F.cross_entropy(
                logits_c.float(),
                sel_targets[s:e].to(logits_c.device),
                reduction='sum',
            )
            total_loss = total_loss + loss_c.to(total_loss.device)

        loss = total_loss / float(k_total)
        # Keep return tensor on GPU 0 / lm_head_dev cleanly for Trainer backward
        loss = loss.to(lm_head_dev)
        return (loss, outputs) if return_outputs else loss

    def training_step(self, model, inputs, num_items_in_batch=None):
        t0 = time.time()
        self._micro_idx = getattr(self, '_micro_idx', 0) + 1
        seq_len = int(inputs['input_ids'].shape[1]) if 'input_ids' in inputs else 0
        loss = super().training_step(model, inputs, num_items_in_batch=num_items_in_batch)
        scale = max(1, int(getattr(self, 'current_gradient_accumulation_steps', 1)))
        raw_loss = float(loss.detach().item()) * scale
        if not math.isfinite(raw_loss):
            raise RuntimeError(f'[NaN GUARD] Non-finite loss={raw_loss} at micro-step {self._micro_idx} (seq_len={seq_len})!')
        print(
            f'[Micro {self._micro_idx} | step~{self.state.global_step}] '
            f'seq={seq_len} | loss={raw_loss:.4f} | dt={time.time() - t0:.1f}s',
            flush=True,
        )
        return loss


class WallClockStopCallback(TrainerCallback):
    """Gracefully stop training before MAX_TRAIN_MINUTES so Step 3 export always finishes safely."""

    def __init__(self, max_minutes: float):
        self.start = time.time()
        self.max_minutes = max_minutes

    def on_log(self, args, state, control, logs=None, **kwargs):
        if not logs or not state.is_local_process_zero:
            return
        loss = logs.get('loss')
        gn = logs.get('grad_norm')
        for name, val in (('loss', loss), ('grad_norm', gn)):
            if isinstance(val, (int, float)) and not math.isfinite(val):
                raise RuntimeError(f'[NaN GUARD] Non-finite {name}={val} at global_step={state.global_step}!')
        elapsed_min = (time.time() - self.start) / 60.0
        parts = [f'step={state.global_step}/{state.max_steps}', f'elapsed={elapsed_min:.1f}m']
        if isinstance(loss, (int, float)):
            parts.append(f'loss={loss:.4f}')
        if isinstance(gn, (int, float)):
            parts.append(f'grad_norm={gn:.4f}')
        if isinstance(logs.get('learning_rate'), (int, float)):
            parts.append(f"lr={logs['learning_rate']:.2e}")
        print('[OptStep] ' + ' | '.join(parts), flush=True)

    def on_step_end(self, args, state, control, **kwargs):
        elapsed_min = (time.time() - self.start) / 60.0
        if elapsed_min >= self.max_minutes:
            print(f'\n[WallClockStop] Reached {elapsed_min:.1f}m >= {self.max_minutes}m cap; stopping cleanly to export adapters!', flush=True)
            control.should_training_stop = True
        return control


def find_language_model_linear_names(model) -> list[str]:
    """Select exact decoder linear modules (skipping vision/audio/ClippableLinear)."""
    pattern = re.compile(
        r'language_model\.layers\.\d+\.(self_attn|mlp)\.(q_proj|k_proj|v_proj|o_proj|gate_proj|up_proj|down_proj)$'
    )
    matched = [name for name, _ in model.named_modules() if pattern.search(name)]
    assert matched, 'No language_model decoder linear modules matched! Check model architecture keys.'
    print(f'Matched {len(matched)} exact language_model linear modules (expected ~410 on Gemma 4 31B)')
    return matched


def export_verified_adapter(src_dir: Path, out_dir: Path, inference_alpha: int) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = json.loads((src_dir / 'adapter_config.json').read_text(encoding='utf-8'))
    cfg['base_model_name_or_path'] = 'google/gemma-4-31b-it-qat-w4a16-ct'
    cfg['target_modules'] = ['q_proj', 'k_proj', 'v_proj', 'o_proj', 'gate_proj', 'up_proj', 'down_proj']
    cfg['lora_alpha'] = inference_alpha
    cfg['inference_mode'] = True
    (out_dir / 'adapter_config.json').write_text(json.dumps(cfg, indent=2), encoding='utf-8')

    tensors = {}
    nonzero_b = 0
    with safe_open(str(src_dir / 'adapter_model.safetensors'), framework='pt', device='cpu') as f:
        for k in f.keys():
            t = f.get_tensor(k).to(torch.bfloat16)
            idx = k.find('language_model.layers.')
            assert idx != -1, f'Unexpected adapter tensor key: {k}'
            norm_k = 'base_model.model.model.' + k[idx:]
            if 'lora_B' in norm_k and t.abs().max().item() > 0:
                nonzero_b += 1
            tensors[norm_k] = t

    assert nonzero_b > 0, 'CRITICAL: All lora_B tensors are zero — training did not update weights!'
    out_st = out_dir / 'adapter_model.safetensors'
    save_file(tensors, str(out_st))
    size_mb = out_st.stat().st_size / (1024 * 1024)
    print(f'Exported {out_dir} (alpha={inference_alpha}, tensors={len(tensors)}, nonzero_B={nonzero_b}, size={size_mb:.1f} MB)')


def _enable_ckpt(model, offload: bool = False) -> None:
    if hasattr(model, 'activation_checkpointing_enable'):
        model.activation_checkpointing_enable(
            activation_checkpointing_kwargs={'use_reentrant': False},
            offload=offload,
        )
    else:
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant': False})


def run_longest_preflight_check(trainer: MemorySafeTrainer, samples: list[dict]) -> None:
    """Run 1 forward+backward step on the single longest sample; auto-enables CPU activation offload if tight."""
    longest = max(samples, key=lambda s: len(s['input_ids']))
    print(f"[Preflight] Running 1 fwd+bwd smoke test on longest sequence ({len(longest['input_ids'])} tokens)...")

    def _run_once(use_offload: bool) -> list[float]:
        _enable_ckpt(trainer.model, offload=use_offload)
        for i in range(torch.cuda.device_count()):
            with torch.cuda.device(i):
                torch.cuda.reset_peak_memory_stats(i)

        t0 = time.time()
        batch = PadDataCollator(trainer.data_collator.pad_id)([longest])
        dev = trainer.model.device
        batch = {k: v.to(dev) for k, v in batch.items()}
        trainer.model.train()
        loss = None
        try:
            with torch.amp.autocast('cuda', dtype=torch.bfloat16):
                loss = trainer.compute_loss(trainer.model, batch)
            fwd_gb = [round(torch.cuda.max_memory_allocated(i) / (1024 ** 3), 2) for i in range(torch.cuda.device_count())]
            print(f'[Preflight fwd done in {time.time() - t0:.1f}s] offload={use_offload} | peak VRAM/GPU (GB): {fwd_gb}')
            loss.backward()

            has_grad = any(
                p.grad is not None and p.grad.abs().max().item() > 0
                for p in trainer.model.parameters()
                if p.requires_grad
            )
            assert has_grad, 'CRITICAL: Zero LoRA parameter received gradient in preflight check!'

            peak_gb = [torch.cuda.max_memory_allocated(i) / (1024 ** 3) for i in range(torch.cuda.device_count())]
            print(
                f'[Preflight PASS in {time.time() - t0:.1f}s] offload={use_offload} | '
                f'loss={loss.item():.4f} | peak VRAM/GPU (GB): {[round(x, 2) for x in peak_gb]}'
            )
            return peak_gb
        finally:
            del loss, batch
            trainer.model.zero_grad(set_to_none=True)
            gc.collect()
            torch.cuda.empty_cache()

    try:
        peak_gb = _run_once(use_offload=False)
        if max(peak_gb) > 20.3:
            print(f'[Preflight] Peak VRAM {max(peak_gb):.2f} GiB > 20.3 GiB safety threshold; switching to CPU activation offload...')
            trainer.args.activation_checkpointing_kwargs = {'use_reentrant': False, 'offload': True}
            _run_once(use_offload=True)
    except torch.cuda.OutOfMemoryError as oom:
        print(f'[Preflight OOM in GPU-only mode: {oom}] Switching cleanly to CPU activation offload (`save_on_cpu`)...')
        traceback.clear_frames(oom.__traceback__)
        del oom
        gc.collect()
        torch.cuda.empty_cache()
        trainer.args.activation_checkpointing_kwargs = {'use_reentrant': False, 'offload': True}
        _run_once(use_offload=True)

    for i in range(torch.cuda.device_count()):
        with torch.cuda.device(i):
            torch.cuda.reset_peak_memory_stats(i)
    torch.cuda.empty_cache()


def discover_model_source() -> tuple[str, bool]:
    """
    Find attached local BF16/NF4 Gemma 4 31B model under `/kaggle/input` (`Internet: OFF` safe).
    Excludes compressed-tensors QAT-W4A16 (`qat` / `-ct`) which is inference-only in PyTorch.
    """
    if MODEL_ID_ONLINE_FALLBACK:
        p = Path(MODEL_ID_ONLINE_FALLBACK)
        return MODEL_ID_ONLINE_FALLBACK, p.exists()

    for cfg in sorted(Path('/kaggle/input').rglob('config.json')):
        s = str(cfg).lower()
        parent_name = cfg.parent.name.lower()
        if (
            '31b' in s
            and 'gemma-4' in s
            and 'qat' not in s
            and 'w4a16' not in s
            and not parent_name.endswith('-ct')
            and list(cfg.parent.glob('*.safetensors'))
        ):
            return str(cfg.parent), True

    # No local BF16 model attached — verify internet before trying HF online
    has_net = False
    try:
        with socket.create_connection(('huggingface.co', 443), timeout=3):
            has_net = True
    except OSError:
        has_net = False

    if not has_net:
        found_cfgs = [str(c.parent) for c in Path('/kaggle/input').rglob('config.json')]
        raise FileNotFoundError(
            'Internet is OFF (standard on Kaggle L4 x4) and BF16 `gemma-4-31b-it` is not mounted!\n'
            'Fix in Kaggle right sidebar -> "+ Add Input" -> Models -> search `gemma-4` by Google -> '
            'select Framework `Transformers`, Variation `gemma-4-31b-it` -> Add!\n'
            f'Detected model configs currently attached: {found_cfgs}'
        )
    return 'unsloth/gemma-4-31B-it-unsloth-bnb-4bit', False


# Canonical Google Gemma 4 chat_template.jinja (2026-07-09) — fixes V1 missing preserve_thinking / tool loops
_CANONICAL_TEMPLATE_B64 = (
    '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'
)


def ensure_canonical_chat_template(processor) -> None:
    """Install Google canonical 2026-07-09 Gemma 4 chat template if attached V1 template lacks thinking/tool loop support."""
    tmpl = None
    src = 'embedded-google-2026-07-09'
    for p in sorted(Path('/kaggle/input').rglob('chat_template.jinja')):
        try:
            txt = p.read_text(encoding='utf-8')
            if all(k in txt for k in ('preserve_thinking', 'continues_into_next', 'reasoning_content')):
                tmpl = txt
                src = str(p)
                break
        except OSError:
            pass
    if tmpl is None:
        tmpl = zlib.decompress(base64.b64decode(_CANONICAL_TEMPLATE_B64)).decode('utf-8')

    processor.chat_template = tmpl
    processor.tokenizer.chat_template = tmpl
    sha = hashlib.sha256(tmpl.encode('utf-8')).hexdigest()[:16]
    print(f'Chat template ready -> source={src}, bytes={len(tmpl)}, sha256={sha}')


class ListDataset(torch.utils.data.Dataset):
    """Minimal Dataset wrapper so `huggingface/datasets` + `pyarrow` is never required."""

    def __init__(self, items: list[dict]):
        self.items = items

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, idx: int) -> dict:
        return self.items[idx]


def main():
    assert torch.cuda.is_available() and torch.cuda.device_count() >= 2, 'Run on Kaggle 4x L4!'
    model_src, is_local = discover_model_source()
    os.environ['USE_HUB_KERNELS'] = 'NO'
    if is_local:
        os.environ['TRANSFORMERS_OFFLINE'] = '1'
        os.environ['HF_HUB_OFFLINE'] = '1'
    print(f'Using {torch.cuda.device_count()} GPUs; loading processor & model from {model_src} (local={is_local})...')

    install_chunked_sdpa_hook()
    install_chunked_mlp_hook()

    processor = AutoProcessor.from_pretrained(model_src, local_files_only=is_local)
    if processor.tokenizer.pad_token_id is None:
        processor.tokenizer.pad_token = processor.tokenizer.eos_token
    ensure_canonical_chat_template(processor)

    samples = load_multiturn_samples(processor)
    train_ds = ListDataset(samples)

    load_kwargs = {
        'device_map': 'balanced',
        'dtype': torch.bfloat16,
        'attn_implementation': 'sdpa',
        'low_cpu_mem_usage': True,
        'local_files_only': is_local,
        'use_kernels': False,
    }
    if 'bnb-4bit' not in model_src.lower():
        load_kwargs['quantization_config'] = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type='nf4',
            bnb_4bit_compute_dtype=torch.bfloat16,
            bnb_4bit_use_double_quant=True,
            llm_int8_skip_modules=[
                'embed_tokens', 'embedding', 'lm_head', 'multi_modal_projector',
                'merger', 'modality_projection', 'router', 'visual', 'vision_tower',
                'audio_tower', 'embed_vision', 'embed_audio', 'embedding_projection',
                'per_layer_input_gate', 'per_layer_projection', 'per_layer_model_projection',
                'patch_embedder',
            ],
        )
    model = AutoModelForImageTextToText.from_pretrained(model_src, **load_kwargs)
    for param in model.parameters():
        param.requires_grad = False
    model.enable_input_require_grads()
    model.config.use_cache = False

    target_paths = find_language_model_linear_names(model)
    lora_cfg = LoraConfig(
        r=LORA_R,
        lora_alpha=LORA_ALPHA_TRAIN,
        target_modules=target_paths,
        lora_dropout=LORA_DROPOUT,
        bias='none',
        task_type='CAUSAL_LM',
    )
    model = get_peft_model(model, lora_cfg)
    model.print_trainable_parameters()
    alloc_gb = [round(torch.cuda.memory_allocated(i) / (1024 ** 3), 2) for i in range(torch.cuda.device_count())]
    print(f'[Model+LoRA ready] VRAM allocated/GPU (GB): {alloc_gb}')

    args = TrainingArguments(
        output_dir=str(OUTPUT_DIR),
        per_device_train_batch_size=1,
        gradient_accumulation_steps=GRAD_ACCUM,
        learning_rate=LR,
        num_train_epochs=EPOCHS,
        warmup_steps=WARMUP_STEPS,
        lr_scheduler_type='cosine',
        logging_steps=1,
        disable_tqdm=True,
        save_strategy='epoch',
        save_total_limit=1,
        bf16=True,
        optim='paged_adamw_8bit',
        activation_checkpointing=True,
        activation_checkpointing_kwargs={'use_reentrant': False},
        report_to='none',
        remove_unused_columns=False,
    )

    trainer = MemorySafeTrainer(
        model=model,
        args=args,
        train_dataset=train_ds,
        data_collator=PadDataCollator(processor.tokenizer.pad_token_id),
        callbacks=[WallClockStopCallback(MAX_TRAIN_MINUTES)],
    )
    run_longest_preflight_check(trainer, samples)
    trainer.train()

    raw_adapter = OUTPUT_DIR / 'raw_adapter'
    model.save_pretrained(str(raw_adapter))
    export_verified_adapter(raw_adapter, EXPORT_ALPHA8_DIR, inference_alpha=8)
    export_verified_adapter(raw_adapter, EXPORT_ALPHA16_DIR, inference_alpha=16)

    # Clean intermediate checkpoints so /kaggle/working stays compact
    for ckpt in OUTPUT_DIR.glob('checkpoint-*'):
        shutil.rmtree(ckpt, ignore_errors=True)

    print('DONE! Step 3 will bundle kaggle_dataset_v22_alpha8 & submission_v22_alpha8.zip.')


if __name__ == '__main__':
    main()
