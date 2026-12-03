"""Contract & packaging tests for declarative ADK SWE-agent submissions."""

from __future__ import annotations

import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

from build_submission import (  # noqa: E402
    SubmissionValidationError,
    package_submission,
    validate_submission_dir,
)


class TestSubmissionContract(unittest.TestCase):
    def test_canonical_submission_dir_is_valid_and_packages(self) -> None:
        sub_dir = ROOT / 'submission'
        self.assertTrue(sub_dir.is_dir(), f'Expected canonical submission dir at {sub_dir}')
        summary = validate_submission_dir(sub_dir)
        self.assertEqual(summary['model'], 'gemma-4-31b-it-qat-w4a16-ct')
        self.assertGreaterEqual(summary['file_count'], 4)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_zip = tmp_path / 'submission.zip'
            ds_dir = tmp_path / 'kaggle_ds'
            res = package_submission(
                sub_dir,
                out_zip,
                dataset_dir=ds_dir,
                kaggle_user='ci-tester',
                dataset_slug='gemma4-agent-ci',
            )
            self.assertTrue(out_zip.is_file())
            self.assertTrue((ds_dir / 'dataset-metadata.json').is_file())
            with zipfile.ZipFile(out_zip, 'r') as zf:
                names = set(zf.namelist())
                self.assertIn('agent.yaml', names)
                self.assertNotIn('dataset-metadata.json', names)
            self.assertGreater(res['zip_bytes'], 0)

    def test_relative_agent_dir_packaging(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_zip = Path(tmp) / 'rel_submission.zip'
            res = package_submission(Path('submission'), out_zip)
            self.assertTrue(out_zip.is_file())
            self.assertGreater(res['zip_bytes'], 0)

    def test_rejects_cyclic_subagent_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'sub.yaml').write_text(
                'name: child\nmodel: gemma-4-31b-it-qat-w4a16-ct\nsub_agents:\n  - config_path: sub.yaml\n',
                encoding='utf-8',
            )
            (root / 'agent.yaml').write_text(
                'name: test_agent\nmodel: gemma-4-31b-it-qat-w4a16-ct\nsub_agents:\n  - config_path: sub.yaml\n',
                encoding='utf-8',
            )
            with self.assertRaises(SubmissionValidationError):
                validate_submission_dir(root)

    def test_build_from_git_ref_v13(self) -> None:
        from build_submission import export_git_ref_submission

        with tempfile.TemporaryDirectory() as tmp:
            extracted = export_git_ref_submission(ROOT, 'v0.13.0', Path(tmp))
            summary = validate_submission_dir(extracted)
            self.assertEqual(summary['adapters'], ['main_lora'])
            self.assertEqual(summary['model'], 'gemma-4-31b-it-qat-w4a16-ct')

    def test_rejects_underscore_skill_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'skills' / 'bad_skill').mkdir(parents=True)
            (root / 'skills' / 'bad_skill' / 'SKILL.md').write_text(
                '---\nname: bad_skill\ndescription: invalid underscore skill\n---\n# Bad\n',
                encoding='utf-8',
            )
            (root / 'agent.yaml').write_text(
                'name: test_agent\nmodel: gemma-4-31b-it-qat-w4a16-ct\nskills:\n  - skills/bad_skill\n',
                encoding='utf-8',
            )
            with self.assertRaises(SubmissionValidationError):
                validate_submission_dir(root)

    def test_rejects_path_traversal_include(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'agent'
            root.mkdir()
            (Path(tmp) / 'secret.md').write_text('outside root', encoding='utf-8')
            (root / 'agent.yaml').write_text(
                'name: test_agent\nmodel: gemma-4-31b-it-qat-w4a16-ct\ninstruction: !include ../secret.md\n',
                encoding='utf-8',
            )
            with self.assertRaises(SubmissionValidationError):
                validate_submission_dir(root)

    def test_rejects_disallowed_extension(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'agent.yaml').write_text(
                'name: test_agent\nmodel: gemma-4-31b-it-qat-w4a16-ct\n',
                encoding='utf-8',
            )
            (root / 'weights.pt').write_bytes(b'not-allowed')
            with self.assertRaises(SubmissionValidationError):
                validate_submission_dir(root)


if __name__ == '__main__':
    unittest.main()
