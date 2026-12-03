# ADR-001: Single LlmAgent + Progressive Skills vs Read-Only Sub-Agent

## Status
Accepted (Validated in `v0.13.0` 🏆 — Public `0.17`, Private `0.18`)

## Context
The competition starter kit includes a root `LlmAgent` delegating exploration to a read-only `code_analyzer` `agent_tool` (`skip_summarization: true`). Two competing patterns emerged across our ablations (`V1–V13`):
- Keep `code_analyzer` sub-agent (`V1–V8`, `V10–V11`): isolates `read_file` bloat from root context and achieved `0.18` Private in `V8` once `max_time_minutes` increased from `4 -> 6` min (`V4`: `0.10` -> `V8`: `0.18`).
- Replace sub-agent calls with a single disciplined `LlmAgent` + progressive-disclosure `skills/swe-patterns/SKILL.md` (`V13`): removes cross-agent serialization/nudge overhead inside `swegemma` while supplying per-repository file maps (`FastAPI`, `Rich`, `Requests`) on demand.

## Decision
Use a single `LlmAgent` with strict slice reading (`80–120` lines) and lowercase kebab-case ADK `skills/` (`skills/swe-patterns/SKILL.md`) in `v0.13.0+`.

## Alternatives Considered
- **Sub-agent `code_analyzer` (`V8`)**: Strong isolation on large files (`0.18` Private at `6m`), but under-performed on Public (`0.12`) and added delegation overhead (`V9` removal without `SKILL.md` dropped to `0.08` Private).
- **Behavioral in-prompt rules (`V3`, `V11`)**: Quantized `31B W4A16` degrades sharply as instruction length grows (`V3: 0.08` Pub, `V11: 0.06` Pub).

## Consequences
- `V13` achieved our highest combined cross-split score (**`0.175`**: `0.17` Public, `0.18` Private).
- ADK skill directory and `SKILL.md` YAML frontmatter `name:` must strictly match lowercase kebab-case (`swe-patterns`), otherwise validation fails silently on every task (`V12: 0.00`).
