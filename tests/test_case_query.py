"""回归验证：Agent 真正能读到协议要求的案例信息。"""
from pathlib import Path
import json
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / 'tools' / 'query_case_library.py'
sys.path.insert(0, str(ROOT / 'tools'))
import query_case_library as query


class CaseQueryTests(unittest.TestCase):
    def test_default_json_preserves_all_required_research_fields(self):
        result = subprocess.run([sys.executable, str(TOOL), '--engine', 'E06',
                                 '--format', 'json'], check=True, text=True,
                                capture_output=True)
        cases = json.loads(result.stdout)
        self.assertTrue(cases)
        for case in cases:
            for key in ('reusable_principles', 'anti_copy_boundary',
                        'escalation_pattern', 'ending_function',
                        'medium_advantage', 'production_profile'):
                self.assertTrue(case[key], key)

    def test_full_text_does_not_silently_drop_case_contents(self):
        result = subprocess.run([sys.executable, str(TOOL), '--engine', 'E06',
                                 '--full', '--max-results', '1'], check=True,
                                text=True, capture_output=True)
        # 在终端的默认 text 模式检索，也必须拿到深层制作风险和来源。
        self.assertIn('main_generation_risks:', result.stdout)
        self.assertIn('source_urls:', result.stdout)
        self.assertIn('escalation_pattern:', result.stdout)


if __name__ == '__main__':
    unittest.main()
