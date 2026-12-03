"""Static portability, syntax, CLI, and notebook integrity tests."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestScriptsAndNotebooks(unittest.TestCase):
    def test_all_scripts_parse_and_have_no_personal_paths(self) -> None:
        scripts = sorted((ROOT / 'scripts').glob('*.py'))
        self.assertGreaterEqual(len(scripts), 6)
        for sp in scripts:
            text = sp.read_text(encoding='utf-8')
            ast.parse(text, filename=str(sp))
            self.assertNotIn('/Users/', text, f'Hardcoded local macOS path in {sp.name}')
            self.assertNotIn('abhishekabhishek', text, f'Hardcoded local username in {sp.name}')
            self.assertNotIn('aureliox', text, f'Hardcoded Kaggle username in {sp.name}')

    def test_cli_help_flags_work(self) -> None:
        cli_scripts = [
            'scripts/build_submission.py',
            'scripts/build_offline_train_kit.py',
            'scripts/build_teacher_traces.py',
            'scripts/build_v2_frontier_traces.py',
        ]
        for rel in cli_scripts:
            proc = subprocess.run(
                [sys.executable, str(ROOT / rel), '--help'],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f'--help failed for {rel}: {proc.stderr}')

    def test_notebooks_valid_json_and_portable(self) -> None:
        notebooks = sorted((ROOT / 'notebooks').glob('*.ipynb'))
        self.assertEqual(len(notebooks), 3)
        for nb_path in notebooks:
            raw = nb_path.read_text(encoding='utf-8')
            self.assertNotIn('/Users/', raw, f'Hardcoded local path in {nb_path.name}')
            self.assertNotIn('aureliox', raw, f'Hardcoded Kaggle username in {nb_path.name}')
            nb = json.loads(raw)
            self.assertGreaterEqual(nb.get('nbformat', 0), 4)
            for idx, cell in enumerate(nb.get('cells', [])):
                if cell.get('cell_type') == 'code':
                    src = ''.join(cell.get('source', []))
                    cleaned = '\n'.join(l for l in src.splitlines() if not l.lstrip().startswith('!'))
                    ast.parse(cleaned, filename=f'{nb_path.name}:cell_{idx}')


if __name__ == '__main__':
    unittest.main()
