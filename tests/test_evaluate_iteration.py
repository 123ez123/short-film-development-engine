"""使用人工构造数据测试计算与证据完整性，不读取项目故事或真实评审。"""

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


TOOL_PATH = Path(__file__).resolve().parents[1] / "tools" / "evaluate_iteration.py"
SPEC = importlib.util.spec_from_file_location("evaluate_iteration", TOOL_PATH)
ev = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ev)


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "SKILL.md").write_text("测试规则", encoding="utf-8")
        for dirname in ("references", "tools", "round/reviews", "round/stories", "round/packets"):
            (self.root / dirname).mkdir(parents=True, exist_ok=True)
        (self.root / "tools/evaluate_iteration.py").write_text("# 测试工具", encoding="utf-8")
        self.round = self.root / "round"
        self.manifest = {"mode": "qualification", "candidate_fingerprint": ev.fingerprint(self.root)["fingerprint"],
                         "unresolved_issues": [], "candidate_behavior_regression": False, "stories": []}
        for number in range(6):
            for version in ("baseline", "candidate"):
                sid = f"{version}-{number}"
                self.manifest["stories"].append({"id": sid, "version": version,
                                                "brief_id": f"brief-{number // 2}", "pair_id": f"pair-{number}"})
                (self.round / "stories" / f"{sid}.md").write_text(f"人工测试正文 {sid}", encoding="utf-8")
        (self.round / "packets/anonymous.md").write_text("人工匿名稿", encoding="utf-8")
        self.reviews = []
        for reviewer in range(3):
            self.reviews.append({"reviewer_id": f"judge-{reviewer}", "scores": [
                {"story_id": story["id"], "dimensions": list(ev.DIMENSION_MAXIMA), "core_failures": [],
                 "brief_violation": False, "originality_high_risk": False, "evidence": [], "confidence": "high"}
                for story in self.manifest["stories"]], "preferences": [
                    {"pair_id": f"pair-{number}", "preferred_story_id": f"candidate-{number}", "reason": "人工票据"}
                    for number in range(6)]})
        ev.freeze(self.round)

    def write_inputs(self):
        ev.write_json(self.round / "manifest.json", self.manifest)
        for index, review in enumerate(self.reviews):
            ev.write_json(self.round / "reviews" / f"judge-{index}.json", review)

    def summary(self):
        self.write_inputs()
        return ev.summarize(self.round, self.root)

    def release_rounds(self):
        self.write_inputs()
        directories = []
        for sequence in (1, 2, 3):
            directory = self.root / f"release-round-{sequence}"
            shutil.copytree(self.round, directory)
            manifest = ev.load_json(directory / "manifest.json")
            manifest["sequence"] = sequence
            for story in manifest["stories"]:
                story["brief_id"] = f"new-round-{sequence}-{story['brief_id']}"
            ev.write_json(directory / "manifest.json", manifest)
            directories.append(directory)
        return directories

    def score(self, reviewer=0, sid="candidate-0"):
        return next(s for s in self.reviews[reviewer]["scores"] if s["story_id"] == sid)

    def add_flag(self, roots=None, kind=None, reviewer=0, sid="candidate-0"):
        score = self.score(reviewer, sid)
        if roots is not None:
            score["core_failures"] = roots
        if kind:
            score[kind] = True
        score["evidence"] = [{"scene": "测试场", "quote": "人工证据", "issue": "测试问题"}]

    def adjudicate(self, kind, decision="confirmed", reviewer=0, sid="candidate-0", root=None):
        row = {"story_id": sid, "reviewer_id": f"judge-{reviewer}", "kind": kind,
               "decision": decision, "evidence": "独立核查人工测试场及原句", "verified_by": "independent-lead",
               "independent": True}
        if root is not None:
            row["root_id"] = root
        self.manifest.setdefault("adjudications", []).append(row)

    def test_complete_qualification_passes_and_writes_summary(self):
        summary = self.summary()
        self.assertTrue(summary["qualification_pass"])
        self.assertEqual(summary["candidate_pass_count"], 6)
        self.assertEqual(summary["candidate_preference_wins"], 6)
        self.assertEqual(ev.load_json(self.round / "scores-summary.json"), summary)

    def test_fingerprint_stable_includes_self_and_non_python_files(self):
        first = ev.fingerprint(self.root)
        self.assertIn("tools/evaluate_iteration.py", first["files"])
        self.assertEqual(first, ev.fingerprint(self.root))
        (self.root / "tools/.formal.json").write_text("{}", encoding="utf-8")
        second = ev.fingerprint(self.root)
        self.assertNotEqual(first["fingerprint"], second["fingerprint"])
        (self.root / "tools/__pycache__").mkdir()
        (self.root / "tools/__pycache__/cached").write_bytes(b"ignored")
        (self.root / "tools/cached.pyc").write_bytes(b"ignored")
        self.assertEqual(second, ev.fingerprint(self.root))
        (self.root / "tools/evaluate_iteration.py").write_text("# 变更", encoding="utf-8")
        self.assertNotEqual(second["fingerprint"], ev.fingerprint(self.root)["fingerprint"])

    def test_duplicate_reviewer_rejected(self):
        self.reviews[1]["reviewer_id"] = "judge-0"
        with self.assertRaisesRegex(ev.EvaluationError, "评委 ID 无效或重复"):
            self.summary()

    def test_missing_story_and_duplicate_story_rejected(self):
        removed = self.reviews[0]["scores"].pop()
        with self.assertRaisesRegex(ev.EvaluationError, "未完整"):
            self.summary()
        self.reviews[0]["scores"].append(self.reviews[0]["scores"][0])
        with self.assertRaisesRegex(ev.EvaluationError, "故事无效或重复"):
            self.summary()
        self.reviews[0]["scores"][-1] = removed

    def test_score_range_type_and_dimension_count_rejected(self):
        for values in ([11, 10, 15, 15, 15, 15, 10, 10], [-1] * 8,
                       [True] * 8, [1.0] * 8, [1] * 7):
            with self.subTest(values=values):
                self.score()["dimensions"] = values
                with self.assertRaisesRegex(ev.EvaluationError, "八维分数"):
                    self.summary()

    def test_one_two_three_and_more_independent_roots_cap_scores(self):
        for count, expected in ((1, 69), (2, 49), (3, 39), (5, 39)):
            with self.subTest(count=count):
                self.add_flag(roots=[f"root-{i}" for i in range(count)])
                row = next(s for s in self.summary()["stories"] if s["story_id"] == "candidate-0")
                self.assertEqual(row["scores"][0]["raw_total"], 100)
                self.assertEqual(row["scores"][0]["final_total"], expected)
                self.assertEqual(row["median"], 100)
                self.assertFalse(row["passed"])

    def test_duplicate_root_does_not_inflate_failure_count(self):
        self.add_flag(roots=["same-root", "same-root"])
        with self.assertRaisesRegex(ev.EvaluationError, "根因 ID 无效或重复"):
            self.summary()

    def test_cap_does_not_raise_low_raw_score(self):
        self.add_flag(roots=["root"])
        self.score()["dimensions"] = [1] * 8
        row = next(s for s in self.summary()["stories"] if s["story_id"] == "candidate-0")
        self.assertEqual(row["scores"][0]["final_total"], 8)

    def test_one_low_vote_preserved_and_median_80_is_inclusive(self):
        self.score(0)["dimensions"] = [0] * 8
        self.score(1)["dimensions"] = [8, 8, 12, 12, 12, 12, 8, 8]
        self.score(2)["dimensions"] = [8, 8, 12, 12, 12, 12, 8, 8]
        row = next(s for s in self.summary()["stories"] if s["story_id"] == "candidate-0")
        self.assertEqual(row["median"], 80)
        self.assertEqual(row["minimum"], 0)
        self.assertTrue(row["passed"])

    def test_all_flag_kinds_require_independent_resolution(self):
        self.add_flag(roots=["root"], kind="brief_violation")
        self.add_flag(kind="originality_high_risk", reviewer=1)
        summary = self.summary()
        self.assertFalse(summary["qualification_pass"])
        row = next(s for s in summary["stories"] if s["story_id"] == "candidate-0")
        self.assertEqual(len(row["raw_flags"]), 3)
        self.assertEqual(len(row["pending_flags"]), 3)
        for kind, reviewer, root in (("core_failure", 0, "root"), ("brief_violation", 0, None),
                                     ("originality_high_risk", 1, None)):
            self.adjudicate(kind, "dismissed", reviewer, root=root)
        row = next(s for s in self.summary()["stories"] if s["story_id"] == "candidate-0")
        self.assertTrue(row["passed"])
        self.assertEqual(len(row["raw_flags"]), 3)
        self.assertEqual(len(row["dismissed_flags"]), 3)
        self.assertEqual(row["scores"][0]["final_total"], 69)

    def test_confirmed_failure_blocks_story_but_five_candidates_can_pass(self):
        self.add_flag(roots=["root"])
        self.adjudicate("core_failure", root="root")
        self.add_flag(roots=["baseline-root"], sid="baseline-0")
        self.adjudicate("core_failure", sid="baseline-0", root="baseline-root")
        summary = self.summary()
        self.assertTrue(summary["qualification_pass"])
        self.assertEqual(summary["candidate_pass_count"], 5)
        self.assertEqual(summary["confirmed_core_failure_counts"], {"baseline": 1, "candidate": 1})

    def test_confirmed_failure_count_deduplicates_across_judges(self):
        for reviewer in (0, 1):
            self.add_flag(roots=["same-root"], reviewer=reviewer)
            self.adjudicate("core_failure", reviewer=reviewer, root="same-root")
        summary = self.summary()
        self.assertEqual(summary["confirmed_core_failure_counts"]["candidate"], 1)
        self.assertFalse(summary["qualification_pass"])

    def test_adjudication_cannot_be_self_verified_or_without_evidence(self):
        self.add_flag(kind="brief_violation")
        self.adjudicate("brief_violation", "dismissed")
        self.manifest["adjudications"][0]["verified_by"] = "judge-2"
        with self.assertRaisesRegex(ev.EvaluationError, "独立"):
            self.summary()
        self.manifest["adjudications"][0]["verified_by"] = "lead"
        self.manifest["adjudications"][0]["evidence"] = ""
        with self.assertRaisesRegex(ev.EvaluationError, "证据"):
            self.summary()

    def test_ties_and_three_vote_majority(self):
        choices = [("candidate-0", "tie", "tie"), ("candidate-0", "baseline-0", "tie"),
                   ("candidate-0", "candidate-0", "tie"), ("baseline-0", "baseline-0", "candidate-0")]
        expected = ["tie", "tie", "candidate", "baseline"]
        for votes, winner in zip(choices, expected):
            with self.subTest(votes=votes):
                for review, choice in zip(self.reviews, votes):
                    review["preferences"][0]["preferred_story_id"] = choice
                self.assertEqual(self.summary()["pairs"][0]["majority_preference"], winner)

    def test_four_candidate_preference_wins_required(self):
        for pair in (0, 1):
            for review in self.reviews:
                review["preferences"][pair]["preferred_story_id"] = "tie"
        self.assertTrue(self.summary()["qualification_pass"])
        for review in self.reviews:
            review["preferences"][2]["preferred_story_id"] = "tie"
        self.assertFalse(self.summary()["qualification_pass"])

    def test_four_candidate_stories_are_insufficient(self):
        for reviewer in range(3):
            for sid in ("candidate-0", "candidate-1"):
                self.score(reviewer, sid)["dimensions"] = [7, 7, 11, 11, 11, 11, 7, 7]
        summary = self.summary()
        self.assertEqual(summary["candidate_pass_count"], 4)
        self.assertFalse(summary["qualification_pass"])

    def test_partial_adjudication_keeps_other_reviewer_flag_pending(self):
        for reviewer in (0, 1):
            self.add_flag(kind="brief_violation", reviewer=reviewer)
        self.adjudicate("brief_violation", "dismissed")
        summary = self.summary()
        row = next(s for s in summary["stories"] if s["story_id"] == "candidate-0")
        self.assertEqual(len(row["pending_flags"]), 1)
        self.assertFalse(row["passed"])
        self.assertFalse(summary["qualification_pass"])

    def test_preferences_missing_duplicate_and_outside_pair_rejected(self):
        saved = self.reviews[0]["preferences"].pop()
        with self.assertRaisesRegex(ev.EvaluationError, "偏好不完整"):
            self.summary()
        self.reviews[0]["preferences"].append(saved)
        self.reviews[0]["preferences"][0]["preferred_story_id"] = "candidate-1"
        with self.assertRaisesRegex(ev.EvaluationError, "偏好必须属于"):
            self.summary()
        self.reviews[0]["preferences"][0]["preferred_story_id"] = "candidate-0"
        self.reviews[0]["preferences"].append(saved)
        with self.assertRaisesRegex(ev.EvaluationError, "偏好配对无效或重复"):
            self.summary()

    def test_incomplete_pairs_wrong_size_and_wrong_brief_distribution_rejected(self):
        self.manifest["stories"][0]["version"] = "candidate"
        with self.assertRaisesRegex(ev.EvaluationError, "必须恰有"):
            self.summary()
        self.manifest["stories"][0]["version"] = "baseline"
        for story in self.manifest["stories"]:
            story["brief_id"] = "single-brief"
        with self.assertRaisesRegex(ev.EvaluationError, "3 个简报"):
            self.summary()
        self.manifest["stories"].pop()
        with self.assertRaises(ev.EvaluationError):
            self.summary()

    def test_freeze_refuses_overwrite_and_verifies_nested_files(self):
        with self.assertRaisesRegex(ev.EvaluationError, "拒绝覆盖"):
            ev.freeze(self.round)
        self.assertEqual(ev.verify(self.round)["file_count"], 13)
        (self.round / "packets/nested").mkdir()
        (self.round / "packets/nested/new.md").write_text("新增", encoding="utf-8")
        with self.assertRaisesRegex(ev.EvaluationError, "新增"):
            ev.verify(self.round)

    def test_freeze_detects_tampering_removal_and_cli_nonzero(self):
        path = self.round / "stories/candidate-0.md"
        original = path.read_bytes()
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ev.EvaluationError, "修改"):
            ev.verify(self.round)
        run = subprocess.run([sys.executable, str(TOOL_PATH), "verify", "--dir", str(self.round)],
                             capture_output=True, text=True)
        self.assertNotEqual(run.returncode, 0)
        path.write_bytes(original)
        path.unlink()
        with self.assertRaisesRegex(ev.EvaluationError, "缺失"):
            ev.verify(self.round)

    def test_missing_freeze_and_fingerprint_mismatch_block_qualification(self):
        (self.round / "frozen-stories.json").unlink()
        self.assertFalse(self.summary()["qualification_pass"])
        ev.freeze(self.round)
        (self.root / "references/new.md").write_text("新规则", encoding="utf-8")
        summary = self.summary()
        self.assertFalse(summary["qualification_pass"])
        self.assertFalse(summary["fingerprint_matches"])

    def test_unresolved_issue_and_reported_regression_block_round(self):
        self.manifest["unresolved_issues"] = ["待核证的分歧"]
        self.assertFalse(self.summary()["qualification_pass"])
        self.manifest["unresolved_issues"] = []
        self.manifest["candidate_behavior_regression"] = True
        self.assertFalse(self.summary()["qualification_pass"])
        del self.manifest["candidate_behavior_regression"]
        summary = self.summary()
        self.assertTrue(summary["qualification_pass"])
        self.assertIsNone(summary["candidate_behavior_regression"])
        self.assertEqual(summary["behavior_regression_status"], "unknown")

    def test_development_single_story_without_preferences(self):
        self.manifest["mode"] = "development"
        self.manifest["stories"] = [self.manifest["stories"][1]]
        self.manifest["stories"][0]["pair_id"] = None
        for index, review in enumerate(self.reviews):
            review["scores"] = [self.score(index)]
            del review["preferences"]
        summary = self.summary()
        self.assertEqual(summary["candidate_pass_count"], 1)
        self.assertEqual(summary["pairs"], [])
        self.assertFalse(summary["qualification_pass"])

    def test_duplicate_json_fields_rejected(self):
        path = self.root / "duplicate.json"
        path.write_text('{"score": 1, "score": 2}', encoding="utf-8")
        with self.assertRaisesRegex(ev.EvaluationError, "字段重复"):
            ev.load_json(path)

    def test_release_three_consecutive_new_rounds_pass_and_recompute_summaries(self):
        directories = self.release_rounds()
        for directory in directories:
            ev.write_json(directory / "scores-summary.json", {"qualification_pass": False})
        result = ev.release_check(directories, self.root)
        self.assertTrue(result["release_pass"])
        self.assertEqual(result["final_fingerprint"], ev.fingerprint(self.root)["fingerprint"])
        self.assertEqual([row["sequence"] for row in result["rounds"]], [1, 2, 3])
        for row, directory in zip(result["rounds"], directories):
            self.assertEqual(row["summary_sha256"], ev.file_hash(directory / "scores-summary.json"))
            self.assertTrue(row["qualification_pass"])
            self.assertEqual(row["candidate_pass_count"], 6)
            self.assertEqual(row["candidate_preference_wins"], 6)

    def test_release_repeated_directory_is_rejected_including_path_alias(self):
        directories = self.release_rounds()
        directories[2] = directories[0] / ".." / directories[0].name
        with self.assertRaisesRegex(ev.EvaluationError, "目录不能重复"):
            ev.release_check(directories, self.root)
        run = subprocess.run([sys.executable, str(TOOL_PATH), "release-check", "--rounds",
                              *map(str, directories)], capture_output=True, text=True)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("目录不能重复", run.stderr)

    def test_release_different_fingerprint_fails(self):
        directories = self.release_rounds()
        path = directories[1] / "manifest.json"
        manifest = ev.load_json(path)
        manifest["candidate_fingerprint"] = "0" * 64
        ev.write_json(path, manifest)
        result = ev.release_check(directories, self.root)
        self.assertFalse(result["release_pass"])
        self.assertTrue(any("指纹不一致" in reason for reason in result["blocking_reasons"]))

    def test_release_sequence_gap_reverse_and_noninteger_rejected(self):
        directories = self.release_rounds()
        for sequences in ((1, 3, 4), (3, 2, 1), (1, 1, 2)):
            with self.subTest(sequences=sequences):
                for directory, sequence in zip(directories, sequences):
                    manifest = ev.load_json(directory / "manifest.json")
                    manifest["sequence"] = sequence
                    ev.write_json(directory / "manifest.json", manifest)
                result = ev.release_check(directories, self.root)
                self.assertFalse(result["release_pass"])
                self.assertTrue(any("不连续递增" in reason for reason in result["blocking_reasons"]))
        manifest["sequence"] = True
        ev.write_json(directories[2] / "manifest.json", manifest)
        with self.assertRaisesRegex(ev.EvaluationError, "sequence 必须是整数"):
            ev.release_check(directories, self.root)

    def test_release_missing_sequence_rejected(self):
        directories = self.release_rounds()
        path = directories[0] / "manifest.json"
        manifest = ev.load_json(path)
        del manifest["sequence"]
        ev.write_json(path, manifest)
        with self.assertRaisesRegex(ev.EvaluationError, "manifest.sequence"):
            ev.release_check(directories, self.root)

    def test_release_development_round_cannot_count(self):
        directories = self.release_rounds()
        path = directories[1] / "manifest.json"
        manifest = ev.load_json(path)
        manifest["mode"] = "development"
        ev.write_json(path, manifest)
        result = ev.release_check(directories, self.root)
        self.assertFalse(result["release_pass"])
        self.assertFalse(result["rounds"][1]["qualification_pass"])

    def test_release_repeated_brief_between_rounds_fails(self):
        directories = self.release_rounds()
        first_manifest = ev.load_json(directories[0] / "manifest.json")
        reused_brief = first_manifest["stories"][0]["brief_id"]
        path = directories[2] / "manifest.json"
        manifest = ev.load_json(path)
        brief_to_replace = manifest["stories"][0]["brief_id"]
        for story in manifest["stories"]:
            if story["brief_id"] == brief_to_replace:
                story["brief_id"] = reused_brief
        ev.write_json(path, manifest)
        result = ev.release_check(directories, self.root)
        self.assertFalse(result["release_pass"])
        self.assertTrue(any("简报重复" in reason for reason in result["blocking_reasons"]))

    def test_release_failing_round_and_tampered_freeze_cannot_pass(self):
        directories = self.release_rounds()
        path = directories[1] / "manifest.json"
        manifest = ev.load_json(path)
        manifest["unresolved_issues"] = ["未解决的独立复核"]
        ev.write_json(path, manifest)
        self.assertFalse(ev.release_check(directories, self.root)["release_pass"])
        (directories[2] / "stories/candidate-0.md").write_text("篡改", encoding="utf-8")
        with self.assertRaisesRegex(ev.EvaluationError, "冻结核验失败"):
            ev.release_check(directories, self.root)


if __name__ == "__main__":
    unittest.main()
