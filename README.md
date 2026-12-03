# Gemma 4 Developer Agent (`gemma4-agent`)

A plug-and-play repository for building, validating, benchmarking, and fine-tuning **Gemma 4 31B autonomous SWE bug-fixing agents** on Kaggle's `4x NVIDIA L4` stack (`adk-submission` + `swegemma` + `vLLM` / `transformers`).

Built iteratively across **22 controlled versions (`V0 → V22`)**, reaching **`0.20` Public Leaderboard** (`V21`, `5/15` local dev) and **`0.18` Private Leaderboard** (`V13`, `0.17` Public / `0.18` Private; `V8`, `0.12` Public / `0.18` Private), plus a full **offline `4x L4` NF4 QLoRA training pipeline** with `O(L)` chunked attention and MLP memory hooks.

---

## Quickstart (Plug & Play)

### 1. Clone & Verify Locally (`< 10s`)
```bash
git clone https://github.com/AbhiKhrwl/gemma4-agent.git
cd gemma4-agent
pip install -r requirements.txt

# Run contract, CLI portability, and notebook integrity checks
python3 -m unittest discover -s tests -v
```

### 2. Validate & Build a Competition `submission.zip`
Customize [`submission/`](submission/) (prompts, sampling config, eval budgets, skills, or adapters) and build a validated archive:
```bash
# Build dist/submission.zip + optional Kaggle dataset directory
python3 scripts/build_submission.py \
  --agent-dir submission \
  --out-zip dist/submission.zip \
  --dataset-dir dist/kaggle_dataset \
  --kaggle-user "$KAGGLE_USERNAME"
```

### 3. Build Any Historical Version (`v0.0.0-baseline` → `v0.21.0`) in One Command
Every version tested during the competition is a clean sequential commit & tag updating [`submission/`](submission/):
```bash
git tag -l
git show v0.13.0:submission/prompts/system.md   # Inspect V13 (0.18 Private / 0.17 Public)
git diff v0.13.0 v0.21.0 -- submission/         # Exact diff between V13 and V21

# Package V13 (best cross-split generalist) or V8 directly from Git tag
python3 scripts/build_submission.py --git-ref v0.13.0 --out-zip dist/submission_v13.zip
```

---

## Repository Structure

```text
gemma4-agent/
├── submission/                        # Canonical ADK agent bundle (edit here to customize)
│   ├── agent.yaml                     # Root LlmAgent wiring, tools & sampling include
│   ├── eval_config.yaml               # Per-task command timeout, calls, turns, wall-time
│   ├── configs/sampling.yaml          # temperature, top_p, max_output_tokens, thinking_budget
│   ├── prompts/system.md              # 3-phase SWE locate -> fix/pytest -> submit instructions
│   └── skills/swe-patterns/SKILL.md   # Progressive-disclosure repository fix patterns
├── scripts/                           # Plug-and-play CLI tools
│   ├── build_submission.py            # Offline schema/!include/kebab-case/size validator & packager
│   ├── kaggle_collect_trajectories.py # Zero-leakage native trace collector
│   ├── build_teacher_traces.py        # SWE-smith -> ATIF v1.7 trajectory converter
│   ├── build_v2_frontier_traces.py    # Frontier DeepSeek/GLM resolved trace ETL + AST/leakage gates
│   ├── build_offline_train_kit.py     # Offline Linux cp312 wheel closure & trace bundler
│   └── kaggle_train_qlora_4xl4.py     # Multi-GPU 4x L4 QLoRA trainer (O(L) SDPA + MLP hooks)
├── notebooks/                         # Ready to import on Kaggle (`File -> Import Notebook`)
│   ├── 1_kaggle_collect_traces.ipynb
│   ├── 2_kaggle_train_qlora_4xl4.ipynb
│   └── 3_kaggle_benchmark_v22.ipynb
├── tests/                             # Offline unit, contract & notebook integrity checks
├── docs/                              # ADRs, experiment logs, diagnostics & competition notes
├── CHANGELOG.md
├── LICENSE                            # MIT
└── requirements.txt
```

---

## Benchmark Progression (`V0 → V22`)

| Tag / Version | Key Change | Dev (`15` tasks) | Public LB | Private LB | Outcome |
|---|---|---:|---:|---:|---|
| `v0.0.0-baseline` | Untouched starter (`1m`, `10` calls, dummy LoRA) | — | `0.05` | `0.00` | Baseline |
| `v0.1.0` (`V1`) | `4m`, `40` calls, rewritten prompt + analyzer | — | `0.13` | `0.10` | First baseline uplift |
| `v0.4.0` (`V4`) | `V1` + `/tmp` heredoc + error style rule | `4/15` | `0.13` | `0.10` | Removed `V3` bloat |
| `v0.8.0` (`V8`) | `V4` + `max_time_minutes: 4 -> 6` (`code_analyzer`, `16k` output) | — | `0.12` | **`0.18`** | Tied best Private |
| `v0.13.0` (**`V13`**) | **Single `LlmAgent`, `90`-line prompt, kebab `swe-patterns`, `8m`, `28` calls, `temp=0.2`** | `3–4/15` | **`0.17`** | **`0.18`** | **Best Overall Generalist (`0.175` mean)** |
| `v0.14.0` (`V14`) | Removed adapter + mandatory read-test-before-edit | — | `0.15` | `0.12` | Mandatory test read cost calls |
| `v0.15.0` (`V15`/`V15.2`) | `max_tool_calls: 28 -> 35`, `time=8m` | `5/15` (`75.7m`) | Timeout | Timeout | Exceeded 12h cap |
| `v0.18.0` (`V18`) | `V13` + `temperature: 0.2 -> 0.4` | — | `0.17` | `0.13` | Public neutral, Private `-0.05` |
| `v0.19.0` (`V19`) | `V13` + dev-tuned `SKILL.md` rules (`+563B`) | `4/15` (`65.1m`) | `0.17` | `0.13` | Overfit 15 dev tasks |
| `v0.21.0` (**`V21`**) | **Removed dummy LoRA (`enable_lora=False`) + removed `get_status()` polling + `calls=30` + targeted pytest** | **`5/15` (`64.9m`)** | **`0.20`** | `0.12` | **Best Public & fastest 5/15** |
| `v1.4.0` (`V22 alpha8`) | Trained `4x L4` QLoRA (`r=16`, `410` projections, `28` steps) | `3/15` (`86.3m`) | — | — | Not submitted (`7.2x` slower decode on QAT base) |

---

## Multi-GPU `4x L4` QLoRA Pipeline (Plug & Play on Kaggle)

To fine-tune `google/gemma-4-31b-it` completely offline (`Internet: OFF`) across `4x NVIDIA L4` (`24 GB` VRAM/GPU) using [`notebooks/`](notebooks/):

1. **Collect Native Train-Fold Traces** (`notebooks/1_kaggle_collect_traces.ipynb`):
   Runs your agent strictly on non-held-out training tasks (`DIAG_IDS` excluded) and saves ATIF v1.7 traces.
2. **Optional External Frontier Teacher ETL & Offline Wheel Kit**:
   ```bash
   python3 scripts/build_v2_frontier_traces.py --fetch --convert --kaggle-user "$KAGGLE_USERNAME"
   python3 scripts/build_offline_train_kit.py --kaggle-user "$KAGGLE_USERNAME"
   ```
   Upload `kaggle_offline_train_kit.zip` as a private Kaggle dataset containing SHA256-verified Linux `cp312` wheels + curated frontier traces.
3. **Train 4-bit NF4 QLoRA Offline** (`notebooks/2_kaggle_train_qlora_4xl4.ipynb` / [`scripts/kaggle_train_qlora_4xl4.py`](scripts/kaggle_train_qlora_4xl4.py)):
   - `USE_HUB_KERNELS=NO` offline Hub bypass
   - `O(L)` chunked SDPA attention + `O(L)` chunked `Gemma4TextMLP` backward hooks (`chunk_size=1024`)
   - `MemorySafeTrainer` masked logit + CE chunking on supervised tokens only (`< 1.2 GiB`)
   - Canonical `2026-07-09` Gemma 4 chat template preserving native `<|channel>thought` reasoning tokens
   - Longest-sequence (`13,864` tokens) preflight forward+backward test before Epoch 1 + NaN guard + verified `alpha=8` / `alpha=16` adapter export
4. **Offline Evaluation Gate** (`notebooks/3_kaggle_benchmark_v22.ipynb`):
   Benchmarks any exported adapter on the held-out 15-task `DIAG_IDS` split and builds a contract-checked `/kaggle/working/submission.zip`.

---

## Key Engineering Lessons (ADRs)

Detailed Architecture Decision Records live in [`docs/decisions/`](docs/decisions/):
- **[ADR-001](docs/decisions/ADR-001-single-agent-vs-subagent.md)**: Clean single `LlmAgent` + kebab-case `SKILL.md` vs sub-agent delegation (`V8` vs `V13`).
- **[ADR-002](docs/decisions/ADR-002-no-lora-latency-vs-budget.md)**: Why removing a zero-weight placeholder LoRA (`enable_lora=False`) unlocked `0.20` Public, while unpruned `410`-layer LoRA regressed under an `8`-minute cap (`V22` post-mortem).
- **[ADR-003](docs/decisions/ADR-003-gemma4-4xl4-memory-and-template.md)**: Running `13.8k`-token `31B` QLoRA inside `24 GB` L4 GPUs with zero OOM and exact `<|channel>thought` alignment.
- **[ADR-004](docs/decisions/ADR-004-split-variance-and-dev-overfitting.md)**: Small `~60`-task split shake-up (`r = 0.090` Public vs Private correlation), avoiding dev-set rule overfitting, and always manually locking both Kaggle submission slots.

> **Competition Data Note:** Competition task files (`tasks.jsonl`, repository snapshots, graphs, embeddings) belong to the official [Kaggle competition dataset](https://www.kaggle.com/competitions/gemma-4-developer-agent/data) and are intentionally excluded from this repository.

## License
[MIT](LICENSE)
