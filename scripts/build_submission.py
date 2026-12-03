#!/usr/bin/env python3
"""
Validate and package a declarative ADK SWE-agent directory into a Kaggle-ready submission.zip.

Enforces the `adk-submission` / `swegemma` submission contract before packaging:
  - Exactly one root agent config (`agent.yaml`, `agent.yml`, `root_agent.yaml`, `root_agent.yml`)
  - No symlinks, path-traversal, or cyclic !include / sub-agent references
  - Strictly allowed file extensions (`.yaml`, `.yml`, `.md`, `.txt`, `.py`, `.json`, `.safetensors`)
  - Single declared base model (`gemma-4-31b-it-qat-w4a16-ct` unless `--allow-any-model`)
  - Lowercase kebab-case `SKILL.md` frontmatter `name:` matching parent skill directory
  - Adapter weights presence (`adapters/<name>/adapter_config.json` + `.safetensors`) if declared
  - Unpacked archive size `< 3 GiB` and generation/evaluation budget bounds

Usage:
  python3 scripts/build_submission.py --agent-dir submission --out-zip dist/submission.zip
  python3 scripts/build_submission.py --git-ref v0.13.0 --out-zip dist/submission_v13.zip
  python3 scripts/build_submission.py --agent-dir submission --dataset-dir dist/kaggle_dataset --kaggle-user <USER>
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import yaml

ALLOWED_ROOT_CONFIGS = ('agent.yaml', 'agent.yml', 'root_agent.yaml', 'root_agent.yml')
ALLOWED_EXTENSIONS = frozenset({'.yaml', '.yml', '.md', '.txt', '.py', '.json', '.safetensors'})
COMPETITION_MODEL = 'gemma-4-31b-it-qat-w4a16-ct'
MAX_SUBMISSION_BYTES = 3 * 1024 * 1024 * 1024
MAX_CONTEXT_TOKENS = 32768
KEBAB_CASE_RE = re.compile(r'^[a-z0-9]+(-[a-z0-9]+)*$')


class SubmissionValidationError(ValueError):
    """Raised when an agent submission violates structural or competition constraints."""


def _safe_resolve_under_root(
    root_dir: Path,
    base_dir: Path,
    rel_path: str,
    *,
    expect_dir: bool = False,
    label: str = 'path',
) -> Path:
    """Resolve a relative path safely inside `root_dir`, rejecting traversal and missing targets."""
    if not isinstance(rel_path, str) or not rel_path.strip() or '\x00' in rel_path:
        raise SubmissionValidationError(f'Invalid {label}: {rel_path!r}')
    req = Path(rel_path)
    if req.is_absolute() or '..' in req.parts:
        raise SubmissionValidationError(f'Path traversal blocked in {label}: {rel_path!r}')
    target = (base_dir / req).resolve()
    try:
        target.relative_to(root_dir.resolve())
    except ValueError as exc:
        raise SubmissionValidationError(f'{label} escapes agent root: {rel_path!r}') from exc
    ok = target.is_dir() if expect_dir else target.is_file()
    if not ok:
        raise SubmissionValidationError(f'Missing {label} target: {rel_path}')
    return target


def _make_loader(root_dir: Path, base_file: Path, depth: int = 0) -> type[yaml.SafeLoader]:
    if depth > 10:
        raise SubmissionValidationError(f'!include depth exceeded limit (10) at {base_file}')

    class IncludeLoader(yaml.SafeLoader):
        pass

    def _include_constructor(loader: yaml.SafeLoader, node: yaml.Node) -> Any:
        rel_path = loader.construct_scalar(node)
        target = _safe_resolve_under_root(
            root_dir,
            base_file.parent,
            rel_path,
            label=f'!include in {base_file.name}',
        )
        if target.suffix.lower() in ('.md', '.txt'):
            return target.read_text(encoding='utf-8')
        if target.suffix.lower() in ('.yaml', '.yml'):
            sub_loader = _make_loader(root_dir, target, depth + 1)
            return yaml.load(target.read_text(encoding='utf-8'), Loader=sub_loader)
        raise SubmissionValidationError(f'Unsupported !include extension: {rel_path}')

    IncludeLoader.add_constructor('!include', _include_constructor)
    return IncludeLoader


def _load_yaml_with_includes(root_dir: Path, yaml_path: Path) -> dict[str, Any]:
    loader = _make_loader(root_dir, yaml_path)
    data = yaml.load(yaml_path.read_text(encoding='utf-8'), Loader=loader)
    if not isinstance(data, dict):
        raise SubmissionValidationError(f'Expected mapping in {yaml_path.name}, got {type(data).__name__}')
    return data


def _normalize_model(model_name: str) -> str:
    for prefix in ('openai/', 'google/', 'hosted_vllm/', 'custom/'):
        if model_name.startswith(prefix):
            return model_name[len(prefix):]
    return model_name


def _collect_agent_configs(
    root_dir: Path,
    cfg_path: Path,
    cfg: dict[str, Any],
    models: set[str],
    adapters: set[str],
    visited: set[Path],
) -> None:
    resolved_cfg = cfg_path.resolve()
    if resolved_cfg in visited:
        raise SubmissionValidationError(f'Cyclic sub-agent reference detected at {resolved_cfg.name}')
    visited.add(resolved_cfg)

    if model := cfg.get('model'):
        models.add(_normalize_model(str(model)))
    if adapter := cfg.get('adapter'):
        adapters.add(str(adapter))

    sub_paths: list[str] = []
    for sub in cfg.get('sub_agents') or []:
        if isinstance(sub, dict) and sub.get('config_path'):
            sub_paths.append(str(sub['config_path']))
    for tool in cfg.get('tools') or []:
        if isinstance(tool, dict):
            atool = tool.get('agent_tool')
            if isinstance(atool, dict) and atool.get('config_path'):
                sub_paths.append(str(atool['config_path']))

    for rel_sub in sub_paths:
        sub_path = _safe_resolve_under_root(root_dir, root_dir, rel_sub, label='sub-config')
        _collect_agent_configs(
            root_dir,
            sub_path,
            _load_yaml_with_includes(root_dir, sub_path),
            models,
            adapters,
            visited,
        )


def _validate_skills(root_dir: Path, skills: list[str]) -> None:
    for skill_rel in skills:
        skill_dir = _safe_resolve_under_root(
            root_dir,
            root_dir,
            str(skill_rel),
            expect_dir=True,
            label='skill directory',
        )
        skill_md = skill_dir / 'SKILL.md'
        if not skill_md.is_file():
            raise SubmissionValidationError(f'Missing SKILL.md inside {skill_rel}')
        text = skill_md.read_text(encoding='utf-8')
        m = re.match(r'^---\s*\n(.*?)\n---\s*\n', text, flags=re.S)
        if not m:
            raise SubmissionValidationError(f'Missing YAML frontmatter in {skill_rel}/SKILL.md')
        fm = yaml.safe_load(m.group(1)) or {}
        name = str(fm.get('name', ''))
        if not KEBAB_CASE_RE.match(name):
            raise SubmissionValidationError(
                f'Skill frontmatter name {name!r} must be lowercase kebab-case (a-z, 0-9, single hyphens)'
            )
        if name != skill_dir.name:
            raise SubmissionValidationError(
                f'Skill frontmatter name {name!r} does not match directory {skill_dir.name!r}'
            )


def _validate_sampling_and_eval(root_dir: Path, root_cfg: dict[str, Any]) -> None:
    gen = root_cfg.get('generate_content_config') or {}
    if not isinstance(gen, dict):
        raise SubmissionValidationError('generate_content_config must be a mapping')
    if 'temperature' in gen and float(gen['temperature']) < 0.0:
        raise SubmissionValidationError('temperature must be >= 0.0')
    if 'top_p' in gen and not (0.0 <= float(gen['top_p']) <= 1.0):
        raise SubmissionValidationError('top_p must be in [0.0, 1.0]')
    if 'max_output_tokens' in gen and not (1 <= int(gen['max_output_tokens']) <= MAX_CONTEXT_TOKENS):
        raise SubmissionValidationError(f'max_output_tokens must be in [1, {MAX_CONTEXT_TOKENS}]')
    tc = gen.get('thinking_config') or {}
    if isinstance(tc, dict) and 'thinking_budget' in tc:
        if not (0 <= int(tc['thinking_budget']) <= MAX_CONTEXT_TOKENS):
            raise SubmissionValidationError(f'thinking_budget must be in [0, {MAX_CONTEXT_TOKENS}]')

    eval_cfg_path = root_dir / 'eval_config.yaml'
    if eval_cfg_path.is_file():
        ev = (yaml.safe_load(eval_cfg_path.read_text(encoding='utf-8')) or {}).get('evaluation') or {}
        for k in ('timeout_seconds', 'max_tool_calls', 'max_time_minutes', 'max_turns'):
            if k in ev and float(ev[k]) <= 0:
                raise SubmissionValidationError(f'eval_config.yaml evaluation.{k} must be > 0')


def validate_submission_dir(agent_dir: Path, allow_any_model: bool = False) -> dict[str, Any]:
    """Validate an unpacked agent directory against competition rules and return summary metadata."""
    agent_dir = agent_dir.resolve()
    if not agent_dir.is_dir():
        raise SubmissionValidationError(f'Agent directory does not exist: {agent_dir}')

    roots = [name for name in ALLOWED_ROOT_CONFIGS if (agent_dir / name).is_file()]
    if len(roots) == 0:
        raise SubmissionValidationError(f'Missing root config ({", ".join(ALLOWED_ROOT_CONFIGS)}) in {agent_dir}')
    if len(roots) > 1:
        raise SubmissionValidationError(f'Multiple root configs found: {roots}')

    total_bytes = 0
    file_count = 0
    for dirpath, dirnames, filenames in os.walk(agent_dir, followlinks=False):
        parent = Path(dirpath)
        for d in dirnames:
            if (parent / d).is_symlink():
                raise SubmissionValidationError(f'Symlink directory not permitted: {parent / d}')
        dirnames[:] = [d for d in dirnames if not d.startswith('.')]
        for f in filenames:
            if f == '.DS_Store':
                continue
            fp = parent / f
            if fp.is_symlink():
                raise SubmissionValidationError(f'Symlink file not permitted: {fp}')
            if fp.name == 'dataset-metadata.json':
                continue
            ext = fp.suffix.lower()
            if ext not in ALLOWED_EXTENSIONS:
                raise SubmissionValidationError(f'Disallowed file extension {ext!r}: {fp.relative_to(agent_dir)}')
            total_bytes += fp.stat().st_size
            file_count += 1

    if total_bytes > MAX_SUBMISSION_BYTES:
        raise SubmissionValidationError(f'Submission size {total_bytes} exceeds 3 GiB limit')

    root_path = agent_dir / roots[0]
    root_cfg = _load_yaml_with_includes(agent_dir, root_path)
    models: set[str] = set()
    adapters: set[str] = set()
    _collect_agent_configs(agent_dir, root_path, root_cfg, models, adapters, visited=set())

    if len(models) != 1:
        raise SubmissionValidationError(f'Submission must declare exactly 1 unique model; got {sorted(models)}')
    declared_model = next(iter(models))
    if not allow_any_model and declared_model != COMPETITION_MODEL:
        raise SubmissionValidationError(
            f'Competition requires model {COMPETITION_MODEL!r}, got {declared_model!r} (pass --allow-any-model locally)'
        )

    for adp in adapters:
        adp_dir = agent_dir / 'adapters' / adp
        if not (adp_dir / 'adapter_config.json').is_file() or not (adp_dir / 'adapter_model.safetensors').is_file():
            raise SubmissionValidationError(
                f'Adapter {adp!r} requires adapters/{adp}/adapter_config.json and adapter_model.safetensors'
            )

    _validate_skills(agent_dir, list(root_cfg.get('skills') or []))
    _validate_sampling_and_eval(agent_dir, root_cfg)

    return {
        'root_config': roots[0],
        'model': declared_model,
        'adapters': sorted(adapters),
        'file_count': file_count,
        'total_bytes': total_bytes,
    }


def package_submission(
    agent_dir: Path,
    out_zip: Path,
    *,
    allow_any_model: bool = False,
    dataset_dir: Path | None = None,
    kaggle_user: str | None = None,
    dataset_slug: str = 'gemma4-agent-custom',
) -> dict[str, Any]:
    """Validate `agent_dir` and write a root-level competition ZIP archive (plus optional Kaggle dataset)."""
    agent_dir = agent_dir.resolve()
    summary = validate_submission_dir(agent_dir, allow_any_model=allow_any_model)
    out_zip = out_zip.resolve()
    out_zip.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(out_zip, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(agent_dir, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith('.'))
            for fname in sorted(filenames):
                if fname in ('.DS_Store', 'dataset-metadata.json'):
                    continue
                src = Path(dirpath) / fname
                zf.write(src, arcname=src.relative_to(agent_dir).as_posix())

    with zipfile.ZipFile(out_zip, 'r') as zf:
        bad = zf.testzip()
        if bad is not None:
            raise SubmissionValidationError(f'Corrupt zip entry: {bad}')

    summary['out_zip'] = str(out_zip)
    summary['zip_bytes'] = out_zip.stat().st_size

    if dataset_dir is not None:
        dataset_dir = dataset_dir.resolve()
        if dataset_dir.exists():
            shutil.rmtree(dataset_dir)
        shutil.copytree(
            agent_dir,
            dataset_dir,
            ignore=shutil.ignore_patterns('.DS_Store', '__pycache__', '*.pyc', 'dataset-metadata.json'),
        )
        owner = kaggle_user or os.environ.get('KAGGLE_USERNAME', 'your-kaggle-username')
        meta = {
            'title': dataset_slug,
            'id': f'{owner}/{dataset_slug}',
            'licenses': [{'name': 'CC0-1.0'}],
        }
        (dataset_dir / 'dataset-metadata.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
        summary['dataset_dir'] = str(dataset_dir)

    return summary


def export_git_ref_submission(repo_root: Path, git_ref: str, dest_dir: Path) -> Path:
    """Extract `submission/` from any git tag/commit safely into `dest_dir`."""
    proc = subprocess.run(
        ['git', 'archive', '--format=tar', git_ref, 'submission'],
        cwd=repo_root,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode('utf-8', errors='replace').strip()
        raise SubmissionValidationError(f'Failed to extract git ref {git_ref!r}: {err}')
    with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode='r:') as tf:
        tf.extractall(dest_dir, filter='data')
    return dest_dir / 'submission'


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description='Validate and build a Gemma 4 SWE Agent competition submission.zip.')
    ap.add_argument('--agent-dir', type=Path, default=root / 'submission')
    ap.add_argument('--git-ref', type=str, default=None, help='Optional git tag/commit (e.g. v0.13.0) to build from')
    ap.add_argument('--out-zip', type=Path, default=root / 'dist' / 'submission.zip')
    ap.add_argument('--dataset-dir', type=Path, default=None, help='Optional output folder with dataset-metadata.json')
    ap.add_argument('--kaggle-user', type=str, default=os.environ.get('KAGGLE_USERNAME', 'your-kaggle-username'))
    ap.add_argument('--dataset-slug', type=str, default='gemma4-agent-custom')
    ap.add_argument('--allow-any-model', action='store_true', help='Skip strict competition model alias check')
    ap.add_argument('--validate-only', action='store_true', help='Validate agent directory without writing ZIP')
    args = ap.parse_args()

    def _run_on_dir(agent_dir: Path) -> None:
        if args.validate_only:
            summary = validate_submission_dir(agent_dir, allow_any_model=args.allow_any_model)
            print(
                f'VALID submission ({summary["file_count"]} files, {summary["total_bytes"]} bytes): '
                f'model={summary["model"]}, adapters={summary["adapters"]}'
            )
            return
        summary = package_submission(
            agent_dir,
            args.out_zip,
            allow_any_model=args.allow_any_model,
            dataset_dir=args.dataset_dir,
            kaggle_user=args.kaggle_user,
            dataset_slug=args.dataset_slug,
        )
        print(
            f'Packaged {summary["out_zip"]} ({summary["zip_bytes"]} bytes, '
            f'{summary["file_count"]} files, model={summary["model"]}, adapters={summary["adapters"]})'
        )

    if args.git_ref:
        with tempfile.TemporaryDirectory() as tmp:
            extracted = export_git_ref_submission(root, args.git_ref, Path(tmp))
            _run_on_dir(extracted)
    else:
        _run_on_dir(args.agent_dir)


if __name__ == '__main__':
    main()
