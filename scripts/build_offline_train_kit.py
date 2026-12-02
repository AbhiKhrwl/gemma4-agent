"""
Build a single self-contained Kaggle Dataset zip (`kaggle_offline_train_kit.zip`, ~75 MB)
containing:
  1. `wheels/`: Complete Linux x86_64 cp312 wheel closure for offline QLoRA training on
     Kaggle `GPU L4 x4` (`Internet: OFF` enforced on competition L4 sessions).
  2. `traces/` + `resolved_traces_manifest.json`: All 166 curated Nov 2026 frontier traces.
  3. `dataset-metadata.json`: Ready to upload via Kaggle Datasets UI or CLI.

Verifies every downloaded wheel's SHA256 against PyPI and checks final ZIP CRC integrity.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TEACHER_DIR = ROOT / 'kaggle_teacher_traces'
DEFAULT_OUT_DIR = ROOT / 'kaggle_offline_train_kit'
DEFAULT_OUT_ZIP = ROOT / 'kaggle_offline_train_kit.zip'

SEED_PACKAGES = [
    'bitsandbytes',
    'peft',
    'accelerate',
    'transformers',
    'safetensors',
    'tokenizers',
    'huggingface-hub',
    'kernels',
    'regex',
    'psutil',
    'pyyaml',
    'tqdm',
    'packaging',
]
PREINSTALLED_SKIP = {'torch', 'numpy', 'triton'}


def _marker_applies_cp312_linux(marker: str) -> bool:
    if not marker:
        return True
    if 'extra ==' in marker:
        return False
    m = marker.lower()
    if any(os_tok in m for os_tok in ('win32', 'darwin', 'android', 'ios')):
        return False
    if 'sys_platform ==' in m and 'linux' not in m:
        return False
    if 'platform_system ==' in m and 'linux' not in m:
        return False
    if 'platform_machine ==' in m and 'x86_64' not in m and 'amd64' not in m:
        return False
    if re.search(r'python_version\s*<\s*["\']?3\.(1[012]|[0-9])', m):
        return False
    return True


def resolve_linux_cp312_wheels() -> list[dict]:
    """BFS PyPI metadata to resolve all compatible Linux x86_64 cp312 / universal wheels."""
    seen: dict[str, dict] = {}
    queue = list(SEED_PACKAGES)

    while queue:
        pkg = queue.pop(0).lower().replace('_', '-')
        if pkg in seen or pkg in PREINSTALLED_SKIP or pkg.startswith('nvidia-'):
            continue

        req = urllib.request.Request(
            f'https://pypi.org/pypi/{pkg}/json',
            headers={'User-Agent': 'gemma4-offline-kit-builder/1.0'},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            meta = json.loads(resp.read().decode('utf-8'))

        candidates = []
        for entry in meta.get('urls', []):
            fn = entry.get('filename', '')
            if not fn.endswith('.whl') or entry.get('yanked'):
                continue
            if 'py3-none-any' in fn or 'py2.py3-none-any' in fn:
                candidates.append((3, entry))
            elif (
                'manylinux' in fn
                and 'x86_64' in fn
                and 'cp313' not in fn
                and 'cp314' not in fn
                and 'cp315' not in fn
            ):
                if 'cp312-cp312' in fn:
                    candidates.append((5, entry))
                elif 'abi3' in fn or 'py3-none-manylinux' in fn:
                    candidates.append((4, entry))

        if not candidates:
            raise RuntimeError(f'No Linux x86_64 cp312/universal wheel found for {pkg}!')
        candidates.sort(key=lambda pair: pair[0], reverse=True)
        chosen = candidates[0][1]
        seen[pkg] = chosen

        for dep_spec in meta.get('info', {}).get('requires_dist') or []:
            parts = dep_spec.split(';', 1)
            if len(parts) == 2 and not _marker_applies_cp312_linux(parts[1]):
                continue
            dep_name = re.split(r'[\s;<>=!~(\[]', parts[0].strip())[0]
            if dep_name:
                queue.append(dep_name)

    return [seen[k] for k in sorted(seen)]


def download_and_verify_wheels(wheel_infos: list[dict], wheels_dir: Path) -> None:
    wheels_dir.mkdir(parents=True, exist_ok=True)
    for info in wheel_infos:
        fn = info['filename']
        dst = wheels_dir / fn
        expected_sha = info['digests']['sha256']

        if dst.is_file() and hashlib.sha256(dst.read_bytes()).hexdigest() == expected_sha:
            continue

        req = urllib.request.Request(
            info['url'],
            headers={'User-Agent': 'gemma4-offline-kit-builder/1.0'},
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = resp.read()
        actual_sha = hashlib.sha256(data).hexdigest()
        if actual_sha != expected_sha:
            raise RuntimeError(f'SHA256 mismatch for {fn}: {actual_sha} != {expected_sha}')
        dst.write_bytes(data)

        with zipfile.ZipFile(dst, 'r') as zf:
            bad = zf.testzip()
            if bad is not None:
                raise RuntimeError(f'Corrupt wheel ZIP member {bad} in {fn}')
        print(f'  Downloaded & verified: {fn} ({len(data) / (1024 ** 2):.2f} MB)')


def build(
    teacher_dir: Path = DEFAULT_TEACHER_DIR,
    out_dir: Path = DEFAULT_OUT_DIR,
    out_zip: Path = DEFAULT_OUT_ZIP,
    kaggle_user: str | None = None,
) -> None:
    assert (teacher_dir / 'resolved_traces_manifest.json').is_file(), 'Run build_v2_frontier_traces.py first!'

    # Preserve previously verified cached wheels across runs inside /tmp to avoid re-downloading
    cache_dir = Path('/tmp/qlora_wheels_cache')
    print('Resolving Python 3.12 Linux x86_64 wheel closure from PyPI...')
    wheel_infos = resolve_linux_cp312_wheels()
    tot_mb = sum(w['size'] for w in wheel_infos) / (1024 ** 2)
    print(f'Resolved {len(wheel_infos)} wheels ({tot_mb:.2f} MB). Downloading & SHA256-verifying...')
    download_and_verify_wheels(wheel_infos, cache_dir)

    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / 'wheels').mkdir(parents=True, exist_ok=True)
    (out_dir / 'traces').mkdir(parents=True, exist_ok=True)

    for info in wheel_infos:
        shutil.copy2(cache_dir / info['filename'], out_dir / 'wheels' / info['filename'])

    shutil.copy2(teacher_dir / 'resolved_traces_manifest.json', out_dir / 'resolved_traces_manifest.json')
    trace_files = sorted((teacher_dir / 'traces').glob('trace_*.json'))
    for tf in trace_files:
        shutil.copy2(tf, out_dir / 'traces' / tf.name)

    owner = kaggle_user or os.environ.get('KAGGLE_USERNAME', 'your-kaggle-username')
    meta = {
        'title': 'gemma4-offline-train-kit',
        'id': f'{owner}/gemma4-offline-train-kit',
        'licenses': [{'name': 'CC0-1.0'}],
    }
    (out_dir / 'dataset-metadata.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')

    if out_zip.exists():
        out_zip.unlink()
    archive = shutil.make_archive(str(out_zip.with_suffix('')), 'zip', root_dir=out_dir)
    with zipfile.ZipFile(archive, 'r') as zf:
        bad = zf.testzip()
        assert bad is None, f'ZIP CRC error on {bad}'
        n_entries = len(zf.namelist())
    size_mb = Path(archive).stat().st_size / (1024 ** 2)
    print(f'\nBuilt {archive} -> {size_mb:.2f} MB ({n_entries} zip entries: {len(wheel_infos)} wheels + {len(trace_files)} traces)')


def main() -> None:
    ap = argparse.ArgumentParser(description='Bundle offline cp312 QLoRA wheels and curated traces into a Kaggle Dataset ZIP.')
    ap.add_argument('--teacher-dir', type=Path, default=DEFAULT_TEACHER_DIR)
    ap.add_argument('--out-dir', type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument('--zip-out', type=Path, default=DEFAULT_OUT_ZIP)
    ap.add_argument('--kaggle-user', type=str, default=os.environ.get('KAGGLE_USERNAME', 'your-kaggle-username'))
    args = ap.parse_args()
    build(args.teacher_dir, args.out_dir, args.zip_out, args.kaggle_user)


if __name__ == '__main__':
    main()
