"""Regression tests using synthetic, temporary evidence, never production stories."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "evaluate_story_runs.py"
SPEC = importlib.util.spec_from_file_location("evaluate_story_runs", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
engine = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(engine)


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def write(self, path, value):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")

    def ref(self, path, base):
        return {"path": str(path.relative_to(base)),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    def make_run(self, number, version="frozen v1", baseline=False):
        directory = self.root / f"run-{number}"
        directory.mkdir()
        version_file = directory / "version.json"
        self.write(version_file, {"snapshot": version})
        stories = []
        for letter in ("a", "b"):
            story_id = f"{number}-{letter}"
            story_path = directory / f"{letter}.md"
            story_path.write_text(f"Original story {story_id}", encoding="utf-8")
            brief = directory / f"{letter}-brief.md"
            brief.write_text(f"Original brief {story_id}", encoding="utf-8")
            stories.append({"id": story_id, **self.ref(story_path, directory),
                            "brief": self.ref(brief, directory)})
        references = []
        for role in ("screenwriting", "direction_audience", "development_production"):
            reviews = []
            for story in stories:
                scores = dict(zip(engine.DIMENSIONS, (9, 14, 18, 14, 14, 9, 9, 5)))
                reviews.append({"story_id": story["id"], "scores": scores,
                                "total": sum(scores.values()),
                                "strengths": ["Scene 1: specific decision", "Scene 3: visual payoff"],
                                "issues": [{"severity": "minor", "evidence": "Scene 2",
                                            "problem": "A pause could be shorter"},
                                           {"severity": "minor", "evidence": "Scene 4",
                                            "problem": "A sound cue could be clearer"}],
                                "hard_failures": [], "verdict": "recommend", "confidence": "high"})
            path = directory / f"{role}.json"
            self.write(path, {"reviewer_role": role, "reviews": reviews})
            references.append({"role": role, **self.ref(path, directory)})
        manifest = {
            "schema_version": 1, "kind": "baseline" if baseline else "candidate",
            "round": number, "version": self.ref(version_file, directory),
            "stories": stories, "reviews": references,
            "lead": {"name": "lead", "constraints": [
                {"story_id": story["id"], "checks": {
                    key: {"passed": True, "evidence": "Brief and scenes 1-4 verified"}
                    for key in engine.CHECKS}} for story in stories],
                "hard_failures": [], "adjudications": [], "disagreements": []},
        }
        self.write(directory / "manifest.json", manifest)
        return directory

    def manifest(self, directory):
        return json.loads((directory / "manifest.json").read_text(encoding="utf-8"))

    def update_manifest(self, directory, function):
        manifest = self.manifest(directory)
        function(manifest)
        self.write(directory / "manifest.json", manifest)

    def update_review(self, directory, reviewer, function):
        manifest = self.manifest(directory)
        reference = manifest["reviews"][reviewer]
        path = directory / reference["path"]
        document = json.loads(path.read_text(encoding="utf-8"))
        function(document)
        self.write(path, document)
        reference.update(self.ref(path, directory))
        self.write(directory / "manifest.json", manifest)

    def scores(self, directory, reviewer, values, story=0):
        def change(document):
            review = document["reviews"][story]
            review["scores"] = dict(zip(engine.DIMENSIONS, values))
            review["total"] = sum(values)
        self.update_review(directory, reviewer, change)

    def record_disputes(self, directory):
        manifest = self.manifest(directory)
        documents = [json.loads((directory / r["path"]).read_text(encoding="utf-8"))
                     for r in manifest["reviews"]]
        records = []
        for story_index, story in enumerate(manifest["stories"]):
            reviews = [doc["reviews"][story_index] for doc in documents]
            for metric, maximum in {"total": 100, **engine.DIMENSIONS}.items():
                values = [r["total"] if metric == "total" else r["scores"][metric] for r in reviews]
                is_dispute = (max(values) - min(values) > 10 if metric == "total"
                              else (max(values) - min(values)) * 10 > maximum * 3)
                if is_dispute:
                    records.append({"story_id": story["id"], "metric": metric,
                                    "reason": "Different readings retained without rescoring",
                                    "evidence": "Scene 3 action checked against the brief"})
        manifest["lead"]["disagreements"] = records
        self.write(directory / "manifest.json", manifest)

    def adjudication(self, directory, source="issues", index=0, decision="dismissed"):
        manifest = self.manifest(directory)
        manifest["lead"]["adjudications"].append({
            "story_id": manifest["stories"][0]["id"],
            "reviewer_role": manifest["reviews"][0]["role"],
            "source": source, "index": index, "decision": decision,
            "reason": "Checked against prior setup without changing the original score",
            "evidence": "Scene 1 establishes the mechanism used in scene 4",
        })
        self.write(directory / "manifest.json", manifest)

    def evaluate(self, *directories):
        return engine.evaluate_runs(list(directories))

    def assert_error(self, directory, expected):
        report = self.evaluate(directory)
        self.assertFalse(report["passed"])
        self.assertEqual(report["consecutive_passes"], 0)
        self.assertIn(expected, "\n".join(report["errors"]))

    def test_three_rounds_ordered_by_round_not_arguments_and_no_writes(self):
        runs = [self.make_run(i) for i in range(1, 4)]
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        report = self.evaluate(runs[2], runs[0], runs[1])
        self.assertTrue(report["passed"])
        self.assertEqual(report["consecutive_passes"], 3)
        self.assertEqual([r["round"] for r in report["rounds"]], [1, 2, 3])
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_two_passes_are_not_three_and_baseline_does_not_count(self):
        baseline = self.make_run(0, baseline=True)
        report = self.evaluate(baseline, self.make_run(1), self.make_run(2))
        self.assertFalse(report["passed"])
        self.assertEqual(report["consecutive_passes"], 2)

    def test_failed_baseline_is_excluded_from_candidate_streak(self):
        baseline = self.make_run(0, baseline=True)
        self.update_manifest(baseline, lambda m: m["lead"]["constraints"][0]["checks"]["runtime"].update(passed=False))
        report = self.evaluate(baseline, *(self.make_run(i) for i in range(1, 4)))
        self.assertTrue(report["passed"])
        self.assertFalse(report["rounds"][0]["passed"])

    def test_failure_resets_and_three_later_passes_can_qualify(self):
        runs = [self.make_run(i) for i in range(1, 6)]
        self.update_manifest(runs[1], lambda m: m["lead"]["constraints"][0]["checks"]["medium"].update(passed=False))
        partial = self.evaluate(*runs[:4])
        self.assertFalse(partial["passed"])
        self.assertEqual(partial["consecutive_passes"], 2)
        complete = self.evaluate(*runs)
        self.assertTrue(complete["passed"])
        self.assertEqual([r["consecutive_passes"] for r in complete["rounds"]], [1, 0, 1, 2, 3])

    def test_version_change_and_version_reversion_reset(self):
        runs = [self.make_run(1), self.make_run(2), self.make_run(3, "v2"), self.make_run(4)]
        report = self.evaluate(*runs)
        self.assertFalse(report["passed"])
        self.assertEqual([r["consecutive_passes"] for r in report["rounds"]], [1, 2, 1, 1])

    def test_score_boundaries_80_85_and_dimension_70_percent(self):
        run = self.make_run(1)
        for index, values in enumerate(((8, 12, 16, 12, 12, 8, 8, 4),
                                        (8, 13, 17, 13, 13, 8, 8, 5),
                                        (9, 14, 18, 13, 13, 9, 9, 5))):
            self.scores(run, index, values)
        result = engine.evaluate_manifest(run / "manifest.json")
        self.assertTrue(result["passed"])
        self.assertEqual(result["stories"][0]["mean_total"], 85)
        for index in range(3):
            self.scores(run, index, (7, 15, 20, 15, 15, 10, 10, 5))
        self.assertTrue(engine.evaluate_manifest(run / "manifest.json")["passed"])

    def test_one_story_below_mean_fails_entire_round(self):
        run = self.make_run(1)
        for reviewer in range(3):
            self.scores(run, reviewer, (8, 13, 17, 13, 13, 7, 8, 5))
        result = engine.evaluate_manifest(run / "manifest.json")
        self.assertFalse(result["passed"])
        self.assertIn("1-a: mean total below 85", result["failures"])

    def test_low_individual_score_not_compensated_by_high_mean(self):
        run = self.make_run(1)
        self.scores(run, 0, (7, 12, 16, 12, 12, 8, 8, 4))
        self.record_disputes(run)
        result = engine.evaluate_manifest(run / "manifest.json")
        self.assertGreater(result["stories"][0]["mean_total"], 85)
        self.assertIn("1-a: screenwriting total below 80", result["failures"])

    def test_low_dimension_not_compensated_by_total(self):
        run = self.make_run(1)
        for reviewer in range(3):
            self.scores(run, reviewer, (10, 15, 20, 15, 15, 10, 10, 3))
        result = engine.evaluate_manifest(run / "manifest.json")
        self.assertFalse(result["passed"])
        self.assertIn("1-a: production mean below 70 percent", result["failures"])

    def test_hash_mismatches_for_all_evidence_types(self):
        for target in ("story", "brief", "review", "version"):
            with self.subTest(target=target):
                run = self.make_run(len(list(self.root.iterdir())) + 1)
                manifest = self.manifest(run)
                reference = {"story": manifest["stories"][0],
                             "brief": manifest["stories"][0]["brief"],
                             "review": manifest["reviews"][0],
                             "version": manifest["version"]}[target]
                (run / reference["path"]).write_bytes(b"changed after freezing")
                self.assert_error(run, "SHA-256 mismatch")

    def test_missing_file_or_sha_fails_closed(self):
        run = self.make_run(1)
        (run / "a.md").unlink()
        self.assert_error(run, "cannot read")
        run2 = self.make_run(2)
        self.update_manifest(run2, lambda m: m["reviews"][0].pop("sha256"))
        self.assert_error(run2, "missing keys")

    def test_missing_extra_and_duplicate_reviews(self):
        run = self.make_run(1)
        self.update_manifest(run, lambda m: m["reviews"].pop())
        self.assert_error(run, "exactly 3")
        run2 = self.make_run(2)
        self.update_manifest(run2, lambda m: m["reviews"].append(copy.deepcopy(m["reviews"][0])))
        self.assert_error(run2, "exactly 3")
        run3 = self.make_run(3)
        self.update_manifest(run3, lambda m: m["reviews"].__setitem__(1, copy.deepcopy(m["reviews"][0])))
        self.assert_error(run3, "duplicate reviewer role/re-evaluation")

    def test_missing_duplicate_and_unknown_story_review(self):
        run = self.make_run(1)
        self.update_review(run, 0, lambda d: d["reviews"].pop())
        self.assert_error(run, "exactly 2")
        run2 = self.make_run(2)
        self.update_review(run2, 0, lambda d: d["reviews"].__setitem__(1, copy.deepcopy(d["reviews"][0])))
        self.assert_error(run2, "unknown/duplicate story ID")
        run3 = self.make_run(3)
        self.update_review(run3, 0, lambda d: d["reviews"][0].update(story_id="not-in-manifest"))
        self.assert_error(run3, "unknown/duplicate story ID")

    def test_duplicate_story_manifest_id(self):
        run = self.make_run(1)
        self.update_manifest(run, lambda m: m["stories"][1].update(id=m["stories"][0]["id"]))
        self.assert_error(run, "duplicate story ID")

    def test_reviewer_role_mismatch(self):
        run = self.make_run(1)
        self.update_review(run, 0, lambda d: d.update(reviewer_role="unexpected"))
        self.assert_error(run, "reviewer role mismatch")

    def test_score_dimensions_ranges_totals_and_noninteger_values(self):
        mutations = [
            (lambda r: r["scores"].pop("concept"), "missing keys"),
            (lambda r: r["scores"].update(extra=1), "unknown keys"),
            (lambda r: r["scores"].update(concept=11), "out of range"),
            (lambda r: r["scores"].update(concept=-1), "out of range"),
            (lambda r: r["scores"].update(concept=True), "expected an integer"),
            (lambda r: r["scores"].update(concept=9.0), "expected an integer"),
            (lambda r: r.update(total=99), "total != score sum"),
        ]
        for number, (mutate, expected) in enumerate(mutations, 1):
            with self.subTest(expected=expected, number=number):
                run = self.make_run(number)
                self.update_review(run, 0, lambda d: mutate(d["reviews"][0]))
                self.assert_error(run, expected)

    def test_nonfinite_numbers_and_duplicate_json_keys(self):
        for number, token in enumerate(("NaN", "Infinity", "-Infinity", "1e999"), 1):
            with self.subTest(token=token):
                run = self.make_run(number)
                manifest = self.manifest(run)
                ref = manifest["reviews"][0]
                path = run / ref["path"]
                raw = path.read_text(encoding="utf-8").replace('"concept": 9', f'"concept": {token}', 1)
                path.write_text(raw, encoding="utf-8")
                ref.update(self.ref(path, run))
                self.write(run / "manifest.json", manifest)
                self.assert_error(run, "expected an integer" if token == "1e999" else "non-finite")
        run = self.make_run(5)
        path = run / "manifest.json"
        path.write_text(path.read_text(encoding="utf-8").replace('"schema_version": 1', '"schema_version": 1, "schema_version": 1'), encoding="utf-8")
        self.assert_error(run, "duplicate JSON key")

    def test_blocker_requires_adjudication_dismissal_retains_scores(self):
        run = self.make_run(1)
        self.update_review(run, 0, lambda d: d["reviews"][0]["issues"][0].update(severity="blocker"))
        self.assert_error(run, "unresolved blocking issues")
        before = (run / "screenwriting.json").read_bytes()
        self.adjudication(run)
        result = engine.evaluate_manifest(run / "manifest.json")
        self.assertTrue(result["passed"])
        self.assertEqual(before, (run / "screenwriting.json").read_bytes())
        self.update_manifest(run, lambda m: m["lead"]["adjudications"][0].update(decision="upheld"))
        self.assertFalse(engine.evaluate_manifest(run / "manifest.json")["passed"])

    def test_hard_failure_requires_separate_indexed_adjudication(self):
        run = self.make_run(1)
        self.update_review(run, 0, lambda d: d["reviews"][0]["hard_failures"].append("Scene 4 introduces unprepared magic"))
        self.assert_error(run, "unresolved blocking issues/hard failures")
        self.adjudication(run, source="hard_failures")
        self.assertTrue(engine.evaluate_manifest(run / "manifest.json")["passed"])
        self.adjudication(run, source="hard_failures")
        self.assert_error(run, "unknown/duplicate adjudication")

    def test_unrelated_adjudication_does_not_cover_allegation(self):
        run = self.make_run(1)
        self.update_review(run, 0, lambda d: d["reviews"][0]["issues"][0].update(severity="blocker"))
        self.adjudication(run, index=1)
        self.assert_error(run, "unknown/duplicate adjudication")

    def test_disagreement_requires_evidence_and_preserves_scores(self):
        run = self.make_run(1)
        self.scores(run, 0, (10, 15, 20, 15, 15, 10, 10, 5))
        self.scores(run, 1, (6, 13, 17, 13, 13, 8, 8, 5))
        self.assert_error(run, "unresolved score disagreements")
        self.record_disputes(run)
        records = self.manifest(run)["lead"]["disagreements"]
        self.assertEqual({r["metric"] for r in records}, {"total", "concept"})
        self.assertTrue(engine.evaluate_manifest(run / "manifest.json")["passed"])
        self.update_manifest(run, lambda m: m["lead"]["disagreements"][0].update(evidence=""))
        self.assert_error(run, "expected nonempty text")

    def test_exact_disagreement_boundaries_do_not_require_records(self):
        run = self.make_run(1)
        self.scores(run, 0, (10, 15, 20, 15, 15, 10, 10, 5))
        self.scores(run, 1, (7, 14, 18, 14, 14, 9, 9, 5))
        self.assertTrue(engine.evaluate_manifest(run / "manifest.json")["passed"])

    def test_lead_acceptance_missing_unknown_or_failed(self):
        run = self.make_run(1)
        self.update_manifest(run, lambda m: m["lead"]["constraints"][0]["checks"].pop("prohibitions"))
        self.assert_error(run, "missing keys")
        run2 = self.make_run(2)
        self.update_manifest(run2, lambda m: m["lead"]["constraints"][0]["checks"]["runtime"].update(passed="true"))
        self.assert_error(run2, "passed must be boolean")
        run3 = self.make_run(3)
        self.update_manifest(run3, lambda m: m["lead"]["hard_failures"].append({"story_id": "3-a", "problem": "Copied ending", "evidence": "Scene 4 matches source"}))
        self.assertFalse(engine.evaluate_manifest(run3 / "manifest.json")["passed"])

    def test_optional_score_evidence_is_validated(self):
        run = self.make_run(1)
        self.update_review(run, 0, lambda d: d["reviews"][0].update(score_evidence={k: "Scene 1 action" for k in engine.DIMENSIONS}))
        self.assertTrue(engine.evaluate_manifest(run / "manifest.json")["passed"])
        self.update_review(run, 0, lambda d: d["reviews"][0]["score_evidence"].pop("ending"))
        self.assert_error(run, "missing keys")

    def test_real_direction_review_evidence_lists_preserved_and_validated(self):
        # B01's original list shape and scores from evaluation/blind/p01/direct.json;
        # embed representative evidence so the regression has no external dependency.
        evidence = {
            "concept": [
                "01—02场把分手后的最后清点具体化为一块不能再靠搭档挡住的裂口，‘我归还吗？’同时兑现魔术职业、喜剧和关系主题，入口清楚。",
                "隐形配合者替台前人物补漏、以物件背面揭露关系的核心比喻较熟悉，吸引力主要来自执行。",
            ],
            "character": ["01场程悦抛环、藏花、拍正面；02场直接摆动陆川的手遮光，表现她把搭档当作习惯性便利，而非靠人物说明宣布缺点。"],
            "causality": ["02场取回私人物品接物袋才暴露裂口，03场胶带粘不住绒面并带起绒毛，顺次迫使程悦放弃遮掩，物理过程可拍且有后果。"],
            "emotion": ["02场‘我归还吗？’、03场胶带两头翘起再带出袖花、04场‘一人两毛五’，笑点都由当前工作和双方习惯产生，克制且适合表演。"],
            "ending": ["04场高潮是程悦主动让背面被记录并接受押金待审，决定可见、后果具体，没有靠关系宣言替代行动。"],
            "craft": ["幕布正反面、裂口透光、补丁厚薄、半截裤袋衬里，让关系信息成为摄影能捕捉的材料与动作。"],
            "originality": ["接物袋拆下后露缝、绒布不吃胶带、裤袋补丁、五角硬币归入失物碟，都比抽象的‘旧物触情’具体。"],
            "production": ["全片两名出镜角色，一个小剧场及幕布后区域；道具、工作灯和手机照片都易于控制。"],
        }
        run = self.make_run(1)
        self.scores(run, 1, (8, 13, 18, 13, 13, 9, 7, 5))
        self.update_review(run, 1, lambda d: d["reviews"][0].update(score_evidence=evidence))
        review_path = run / "direction_audience.json"
        before = review_path.read_bytes()
        result = engine.evaluate_manifest(run / "manifest.json")
        self.assertTrue(result["passed"])
        self.assertEqual(result["stories"][0]["reviewer_totals"]["direction_audience"], 86)
        self.assertEqual(review_path.read_bytes(), before)
        for invalid in ([], [""], ["  "], ["valid", 1], ["valid", None], [["nested"]]):
            with self.subTest(invalid=invalid):
                self.update_review(run, 1, lambda d: d["reviews"][0]["score_evidence"].update(concept=invalid))
                self.assert_error(run, "expected")
        self.update_review(run, 1, lambda d: d["reviews"][0]["score_evidence"].update(concept="01—02场的单条证据仍有效"))
        self.assertTrue(engine.evaluate_manifest(run / "manifest.json")["passed"])

    def test_optional_issue_classification_preserves_original_review(self):
        run = self.make_run(1)
        for classification in ("explicit_contradiction", "information_gap", "aesthetic_judgment"):
            with self.subTest(classification=classification):
                self.update_review(run, 0, lambda d: d["reviews"][0]["issues"][0].update(classification=classification))
                path = run / "screenwriting.json"
                before = path.read_bytes()
                result = engine.evaluate_manifest(run / "manifest.json")
                self.assertTrue(result["passed"])
                self.assertEqual(path.read_bytes(), before)
        self.update_review(run, 0, lambda d: d["reviews"][0]["issues"][0].update(classification="unrecognized"))
        self.assert_error(run, "unknown issue classification")

    def test_unknown_and_missing_metadata_fail_closed(self):
        mutations = [lambda m: m.update(kind="unknown"),
                     lambda m: m.update(schema_version=2),
                     lambda m: m.update(unexpected=True),
                     lambda m: m.pop("lead"),
                     lambda m: m["lead"].pop("adjudications")]
        for number, mutation in enumerate(mutations, 1):
            run = self.make_run(number)
            self.update_manifest(run, mutation)
            self.assertFalse(self.evaluate(run)["passed"])
            self.assertTrue(self.evaluate(run)["errors"])

    def test_round_gap_duplicate_and_nonpositive_candidate_fail(self):
        first = self.make_run(1)
        third = self.make_run(3)
        self.assertIn("candidate round gap", "\n".join(self.evaluate(first, third)["errors"]))
        second = self.make_run(2)
        self.update_manifest(second, lambda m: m.update(round=1))
        self.assertIn("duplicate round", "\n".join(self.evaluate(first, second)["errors"]))
        self.update_manifest(second, lambda m: m.update(round=0))
        self.assert_error(second, "baseline round must be 0")

    def test_reused_story_or_brief_cannot_count_as_new_sample(self):
        first = self.make_run(1)
        second = self.make_run(2)
        manifest = self.manifest(second)
        original = self.manifest(first)
        (second / "a.md").write_bytes((first / "a.md").read_bytes())
        manifest["stories"][0].update(self.ref(second / "a.md", second))
        (second / "a-brief.md").write_bytes((first / "a-brief.md").read_bytes())
        manifest["stories"][0]["brief"] = self.ref(second / "a-brief.md", second)
        self.write(second / "manifest.json", manifest)
        errors = "\n".join(self.evaluate(first, second)["errors"])
        self.assertIn("reused story content", errors)
        self.assertIn("reused story brief", errors)
        # Different content with a previous story ID is still a duplicate sample ID.
        manifest["stories"][0]["id"] = original["stories"][0]["id"]
        manifest["lead"]["constraints"][0]["story_id"] = original["stories"][0]["id"]
        self.write(second / "manifest.json", manifest)
        for index in range(3):
            self.update_review(second, index, lambda d: d["reviews"][0].update(story_id="1-a"))
        self.assertIn("reused story ID", "\n".join(self.evaluate(first, second)["errors"]))

    def test_invalid_earlier_evidence_prevents_later_success(self):
        runs = [self.make_run(i) for i in range(1, 5)]
        (runs[0] / "a.md").write_bytes(b"post-review edit")
        report = self.evaluate(*runs)
        self.assertFalse(report["passed"])
        self.assertEqual(report["consecutive_passes"], 0)
        self.assertTrue(report["errors"])

    def test_recursive_discovery_duplicate_input_and_empty_input(self):
        for number in range(1, 4):
            self.make_run(number)
        self.assertTrue(self.evaluate(self.root)["passed"])
        self.assert_error(self.root / "missing.json", "No such file")
        self.assertIn("more than once", "\n".join(self.evaluate(self.root, self.root / "run-1")["errors"]))
        self.assertFalse(self.evaluate()["passed"])

    def test_cli_json_exit_codes_and_malformed_json(self):
        first = self.make_run(1)
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.root)],
                                capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["consecutive_passes"], 1)
        self.make_run(2)
        self.make_run(3)
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.root)],
                                capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(result.returncode, 0)
        self.assertTrue(json.loads(result.stdout)["passed"])
        (first / "manifest.json").write_text("{broken", encoding="utf-8")
        self.assert_error(first, "invalid UTF-8 JSON")


if __name__ == "__main__":
    unittest.main()
