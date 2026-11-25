---
name: swe-patterns
description: Repository-specific file maps and fix patterns for FastAPI, Rich, and Requests. Activate when fixing bugs in any of these repos.
---

# Repository Fix Patterns

## FastAPI — Key Files & Functions

**Primary fix locations (by frequency):**

1. **`fastapi/dependencies/utils.py`** — Most bugs live here.
   - `analyze_param()`: Handles parameter type detection (query, path, body, header, cookie). Most common fix target.
   - `get_dependant()`: Builds dependency tree from function signatures. Second most common.
   - `request_params_to_args()`: Converts raw request params to typed args. Check when validation/conversion fails.
   - `solve_dependencies()`: Executes the dependency chain. Check for scope/security propagation bugs.
   - `_validate_value_with_model_field()`: Validates individual field values.

2. **`fastapi/_compat/v2.py`** — Pydantic v2 compatibility layer.
   - `ModelField` dataclass and its `validate()` / `serialize()` methods.
   - `get_schema_from_model_field()`: JSON Schema generation.
   - `copy_field_info()`: FieldInfo cloning for parameter overrides.
   - Bugs often involve missing key checks in dicts or wrong isinstance checks.

3. **`fastapi/routing.py`** — Route registration and request handling.
4. **`fastapi/openapi/utils.py`** — OpenAPI schema generation.

**FastAPI fix guidelines:**
- Most fixes are 1-10 lines in a single file. Don't over-fix.
- Error messages must match existing wording style exactly — grep for similar messages in the same file.
- FastAPI uses full terms: "Query parameter" (never "Query param"), "Path parameter", "Header parameter". Always `grep -n` the file for the exact phrasing before writing any error string.
- When fixing `analyze_param`, check the if/elif chain order — parameter type detection is position-sensitive. Read the FULL chain before inserting a condition — position matters more than logic.
- For dependency injection bugs, trace from `get_dependant()` → `analyze_param()` → `request_params_to_args()`.

## Rich — Key Files & Functions

1. **`rich/console.py`** — Console output, print(), capture, recording.
2. **`rich/cells.py`** — Character width calculation (CJK, emoji, ZWJ). `cell_len()`, `set_cell_size()`.
3. **`rich/segment.py`** — `Segment._split_cells()` handles text splitting at cell boundaries.
4. **`rich/markdown.py`** — Markdown rendering, inline code, tables.
5. **`rich/text.py`** — Text manipulation, `append()`, `append_tokens()`.

**Rich fix guidelines:**
- Cell width bugs: check boundary conditions in loops, off-by-one in slice indices.
- Console bugs: check `end` parameter handling in `print()` and `_render_buffer()`.
- Regex fixes: add new alternatives with `|` — never modify existing capture groups or character classes.
- Never modify Rich's `__init__.py` or style system unless the issue explicitly requires it.

## Requests — Key Files & Functions

1. **`src/requests/utils.py`** — URL parsing, header handling, encoding utilities.
2. **`src/requests/models.py`** — `Request`, `PreparedRequest`, `Response`. `_encode_files()`, `_encode_params()`.
3. **`src/requests/adapters.py`** — HTTP adapter, connection pooling, proxy handling.

**Requests fix guidelines:**
- `_encode_files()` uses `isinstance()` checks for file-like detection. Use `callable(getattr(obj, 'read', None))` pattern, not `hasattr()`.
- Fixes are typically 1-5 lines. Single file. Don't touch multiple locations for one bug.
- Fix ONLY the single function named in the traceback/issue. Never propagate fixes to callers or wrappers.

## Universal Rules
- Read the test file for the function you're fixing BEFORE editing — match expected behavior exactly.
- If the fix needs an error message, copy the EXACT wording pattern from nearby code in the same file. Run `grep -n 'keyword' <file> | head -10` to find exact strings.
- One location, one fix. If you're changing 2+ locations, you're almost certainly wrong.
