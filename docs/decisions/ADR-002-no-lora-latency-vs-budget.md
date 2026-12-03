# ADR-002: Removing Placeholder LoRA (`enable_lora=False`) vs Real QLoRA Latency Trade-off

## Status
Accepted (`v0.21.0` Public `0.20` / Private `0.12`; `V22` post-mortem)

## Context
Inspection of the starter `adapters/main_lora/adapter_model.safetensors` revealed `lora_B.weight` tensors were **100% zeros** (`r=4`, layer `0` only, `217 KB`). Setting `adapter: main_lora` in `agent.yaml` still forced `vLLM` into `enable_lora=True` Punica decode kernels with zero behavioral gain.

Meanwhile, our trained `V22 alpha8` QLoRA (`r=16`, all `410` `language_model` linear layers, `233.6 MiB`) ran at `enable_lora=True` on top of quantized `gemma-4-31b-it-qat-w4a16-ct`.

## Decision
1. Remove the placeholder `main_lora` adapter (`enable_lora=False`) and remove redundant `get_status()` polling in `v0.21.0`, reclaiming decode latency to fund `max_tool_calls: 28 -> 30` and targeted `pytest` verification within the `12h` Kaggle notebook limit.
2. Keep real LoRA adapters disabled by default on the `8`-minute L4 budget until trained longer across all trajectory lengths with concise `<|channel>thought` discipline or paired with tighter `thinking_budget`.

## Consequences
- **`V21` (`enable_lora=False`)**: Fasted 15-task dev benchmark (**`5/15 = 0.33`**, `3,896s` = `64.9 min`, median task time dropped `268s -> 185s`, `rich_3067` `272s -> 66s`) and hit our highest **Public Leaderboard score (`0.20`)**.
- **`V22 alpha8` (`r=16`, `410` layers, `28` optimizer steps)**: Slowed vLLM generation up to `7.2x` (`rich_3067`: `66s -> 477s`, `rich_4077`: `143s -> 484s timeout at 7 calls`), regressing from `5/15 (0.33)` down to `3/15 (0.20)` in `5,181s` (`86.3 min`), proving inference latency matters as much as SFT loss reduction under strict `8`-minute wall-clock caps.
