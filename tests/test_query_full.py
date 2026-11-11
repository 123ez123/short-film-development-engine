"""Regression for the CLI dropping narrative fields in --full text output."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]


class FullCaseOutputTest(unittest.TestCase):
    def test_full_text_retains_fields_returned_by_full_json(self):
        command = [sys.executable, str(ROOT / 'tools/query_case_library.py'),
                   '--engine', 'E03', '--max-results', '1', '--full']
        environment = dict(os.environ, PYTHONUTF8='1')
        full_text = subprocess.run(command, capture_output=True, text=True,
                                   encoding='utf-8', check=True, env=environment).stdout
        full_json = subprocess.run(command + ['--format', 'json'], capture_output=True,
                                   text=True, encoding='utf-8', check=True,
                                   env=environment).stdout
        case = json.loads(full_json)[0]
        self.assertIn(case['dramatic_question'], full_text)
        self.assertIn(case['reusable_principles'][0], full_text)
        self.assertIn(case['anti_copy_boundary'][0], full_text)
        self.assertIn(case['production_profile']['main_generation_risks'][0], full_text)
        self.assertIn(case['source_urls'][0], full_text)


if __name__ == '__main__':
    unittest.main()
