# ADR-003: Multi-GPU `4x L4` QLoRA Memory Architecture & Canonical Gemma 4 Template

## Status
Accepted (Implemented in `scripts/kaggle_train_qlora_4xl4.py` & `notebooks/2_kaggle_train_qlora_4xl4.ipynb`)

## Context
Training `google/gemma-4-31b-it` (BF16 base + NF4 QLoRA `r=16`, `410` linear projections) across `4x NVIDIA L4` (`24 GB` VRAM each) offline (`Internet: OFF`) hit four critical failures during engineering bring-up:
1. `HuggingFace` Hub kernel downloads (`use_kernels=True`) crash offline (`USE_HUB_KERNELS='NO'` required).
2. Naive eager / math SDPA (`O(L^2)` on `head_dim=512` global attention layers) and full-MLP gate/up materialization across `13,864`-token trajectories OOM on GPU 1 (`~21+ GiB` peaks).
3. Unmasked `lm_head` logit computation over full `262,144` vocab x `14k` tokens wastes `~21 GiB` VRAM per step.
4. Stripping native `<|channel>thought` reasoning blocks or using generic chat templates misaligns tool-call delimiters vs serving (`vLLM --tool-call-parser gemma4 --reasoning-parser gemma4`).

## Decision
Implement a single-process `device_map='balanced'` QLoRA stack featuring:
1. **`O(L)` chunked SDPA attention + `O(L)` chunked `Gemma4TextMLP` backward hook** (`chunk_size=1024`), bounded by preflight backward verification on the actual longest dataset sample before Epoch 1.
2. **`MemorySafeTrainer` masked chunked cross-entropy**: computes `lm_head` + final logit softcapping + CE strictly on supervised (`labels != -100`) assistant tokens in `512`-token chunks (`<1.2 GiB`).
3. **Embedded verified `2026-07-09` Gemma 4 chat template** (`sha256=ae53464bf3be2580`, `18,681B`) preserving `<|channel>thought` across multi-turn ATIF v1.7 trajectories (`native` weighted `3x` + `166` leakage-filtered frontier teacher traces).
4. **Live micro-step logging + non-finite loss/grad-norm NaN guard** + `210`-minute wall-clock stop callback exporting verified `alpha=8` (`0.5x`) and `alpha=16` safetensors.

## Consequences
- Trained cleanly on `4x L4` (`Preflight PASS` in `166.2s`, peak VRAM `[14.61, 17.40, 13.37, 0.0] GiB`, zero offload, loss `1.464 -> 0.679` across `28` optimizer steps / `460,353` supervised tokens, `410/410` non-zero `lora_B` tensors verified).
