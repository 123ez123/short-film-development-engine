#!/usr/bin/env python3
"""Read-only, fail-closed audit of externally saved story evaluation runs.

Usage: python tools/evaluate_story_runs.py RUN_DIR [RUN_DIR ...]
A directory containing manifest.json is one run; otherwise its manifest.json
descendants are discovered. JSON is printed to stdout; exit 0 means the latest
candidate version passed three consecutive rounds with complete valid evidence.
Exit 1 means an incomplete/failed evaluation; exit 2 is a CLI usage error.

Manifest schema (all paths relative to the manifest; hashes are SHA-256):
  {"schema_version": 1, "kind": "candidate", "round": 1,
   "version": {"path": "../version.json", "sha256": "..."},
   "stories": [{"id": "a", "path": "a.md", "sha256": "...",
                "brief": {"path": "a-brief.md", "sha256": "..."}}, ...],
   "reviews": [{"role": "screenwriting", "path": "review-1.json",
                "sha256": "..."}, ...],
   "lead": {"name": "lead", "constraints": [
       {"story_id": "a", "checks": {
          "runtime": {"passed": true, "evidence": "..."}, ...}}, ...],
       "hard_failures": [], "adjudications": [], "disagreements": []}}

There must be exactly two stories and three distinct reviewer roles. Review JSON
uses tests/evaluation/rubric.md, optionally with score_evidence for all eight
dimensions. Each dimension's evidence is nonempty text or a nonempty list of
nonempty text entries. Constraint keys are CHECKS below. Lead hard_failures entries have
story_id/problem/evidence. Each reviewer blocker or hard_failure requires one
adjudication with story_id/reviewer_role/source/index/decision/reason/evidence;
source is issues or hard_failures, index is zero-based, and decision is upheld
or dismissed. Every score disagreement above the frozen thresholds requires
one story_id/metric/reason/evidence record (metric is total or a dimension key).

Baseline runs have kind=baseline and round=0; candidates start at round=1 with
no gaps. Baselines are audited but never counted toward the consecutive pass
streak. Stories and briefs cannot be recycled into counted candidate runs.
Any malformed/missing evidence invalidates the overall audit, even when later
rounds pass. Valid low-scoring rounds only reset the streak. No story, review,
manifest, or other file is written by this program.

File hashes establish consistency of the submitted evidence, not its provenance,
generation independence, or the semantic correctness of a lead's adjudication.
The version hash covers the referenced frozen version descriptor's exact bytes;
the caller must preserve the source snapshots described by that descriptor.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any


DIMENSIONS = {
    "concept": 10, "character": 15, "causality": 20, "emotion": 15,
    "ending": 15, "craft": 10, "originality": 10, "production": 5,
}
CHECKS = {
    "runtime", "characters", "locations", "medium", "prohibitions",
    "complete_script", "originality", "causality", "ending_setup",
}
REQUIRED_STREAK = 3


class EvidenceError(ValueError):
    """Submitted evidence cannot be safely evaluated."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def object_keys(value: Any, required: set[str], label: str,
                optional: set[str] | None = None) -> dict[str, Any]:
    require(isinstance(value, dict), f"{label}: expected an object")
    missing = required - value.keys()
    unknown = value.keys() - required - (optional or set())
    require(not missing, f"{label}: missing keys {sorted(missing)}")
    require(not unknown, f"{label}: unknown keys {sorted(unknown)}")
    return value


def nonempty(value: Any, label: str) -> str:
    require(isinstance(value, str) and bool(value.strip()),
            f"{label}: expected nonempty text")
    return value


def array(value: Any, label: str, length: int | None = None) -> list[Any]:
    require(isinstance(value, list), f"{label}: expected a list")
    if length is not None:
        require(len(value) == length, f"{label}: expected exactly {length} entries")
    return value


def integer(value: Any, label: str, minimum: int, maximum: int | None = None) -> int:
    require(type(value) is int, f"{label}: expected an integer (not boolean/float)")
    require(value >= minimum and (maximum is None or value <= maximum),
            f"{label}: out of range")
    return value


def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def invalid_constant(value: str) -> None:
    raise EvidenceError(f"non-finite JSON number: {value}")


def parse_json(data: bytes, label: str) -> Any:
    try:
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_object,
                          parse_constant=invalid_constant)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise EvidenceError(f"{label}: invalid UTF-8 JSON: {exc}") from exc


def file_reference(value: Any, base: Path, label: str,
                   extra: set[str] | None = None) -> tuple[Path, str, bytes]:
    object_keys(value, {"path", "sha256"} | (extra or set()), label)
    path_text = nonempty(value["path"], f"{label}.path")
    digest = nonempty(value["sha256"], f"{label}.sha256").lower()
    require(re.fullmatch(r"[0-9a-f]{64}", digest) is not None,
            f"{label}: invalid SHA-256")
    try:
        path = (base / path_text).resolve()
        data = path.read_bytes()
    except (OSError, ValueError) as exc:
        raise EvidenceError(f"{label}: cannot read {path_text}: {exc}") from exc
    require(bool(data), f"{label}: empty evidence file")
    require(hashlib.sha256(data).hexdigest() == digest,
            f"{label}: SHA-256 mismatch for {path_text}")
    return path, digest, data


def validate_review(review: Any, role: str) -> dict[str, Any]:
    object_keys(review, {"story_id", "scores", "total", "strengths", "issues",
                         "hard_failures", "verdict", "confidence"},
                f"review by {role}", {"score_evidence"})
    story_id = nonempty(review["story_id"], "review.story_id")
    label = f"{role}/{story_id}"
    scores = object_keys(review["scores"], set(DIMENSIONS), f"{label}.scores")
    for key, maximum in DIMENSIONS.items():
        integer(scores[key], f"{label}.{key}", 0, maximum)
    integer(review["total"], f"{label}.total", 0, 100)
    require(review["total"] == sum(scores.values()), f"{label}: total != score sum")
    strengths = array(review["strengths"], f"{label}.strengths")
    require(len(strengths) >= 2, f"{label}: at least two strengths required")
    for strength in strengths:
        nonempty(strength, f"{label}.strength")
    issues = array(review["issues"], f"{label}.issues")
    require(len(issues) >= 2, f"{label}: at least two issues required")
    for issue in issues:
        object_keys(issue, {"severity", "evidence", "problem"}, f"{label}.issue",
                    {"classification"})
        if "classification" in issue:
            require(issue["classification"] in (
                "explicit_contradiction", "information_gap", "aesthetic_judgment"),
                f"{label}: unknown issue classification")
        require(issue["severity"] in ("blocker", "major", "minor"),
                f"{label}: unknown issue severity")
        nonempty(issue["evidence"], f"{label}.issue.evidence")
        nonempty(issue["problem"], f"{label}.issue.problem")
    for failure in array(review["hard_failures"], f"{label}.hard_failures"):
        nonempty(failure, f"{label}.hard_failure")
    require(review["verdict"] in ("develop", "consider", "recommend"),
            f"{label}: unknown verdict")
    require(review["confidence"] in ("low", "medium", "high"),
            f"{label}: unknown confidence")
    if "score_evidence" in review:
        evidence = object_keys(review["score_evidence"], set(DIMENSIONS),
                               f"{label}.score_evidence")
        for key, value in evidence.items():
            evidence_label = f"{label}.score_evidence.{key}"
            if isinstance(value, list):
                require(bool(value), f"{evidence_label}: expected a nonempty list")
                for index, entry in enumerate(value):
                    nonempty(entry, f"{evidence_label}[{index}]")
            else:
                nonempty(value, evidence_label)
    return review


def adjudicate(lead: Any, story_ids: set[str],
               allegations: set[tuple[str, str, str, int]],
               disputes: set[tuple[str, str]]) -> list[str]:
    object_keys(lead, {"name", "constraints", "hard_failures", "adjudications",
                       "disagreements"}, "lead")
    nonempty(lead["name"], "lead.name")
    failures: list[str] = []
    checked: set[str] = set()
    for entry in array(lead["constraints"], "lead.constraints", 2):
        object_keys(entry, {"story_id", "checks"}, "constraint acceptance")
        story_id = nonempty(entry["story_id"], "constraint.story_id")
        require(story_id in story_ids and story_id not in checked,
                f"constraint acceptance: unknown/duplicate story {story_id}")
        checked.add(story_id)
        checks = object_keys(entry["checks"], CHECKS, f"{story_id}.checks")
        for key, check in checks.items():
            object_keys(check, {"passed", "evidence"}, f"{story_id}.{key}")
            require(type(check["passed"]) is bool, f"{story_id}.{key}: passed must be boolean")
            nonempty(check["evidence"], f"{story_id}.{key}.evidence")
            if not check["passed"]:
                failures.append(f"{story_id}: lead constraint/hard-failure check failed: {key}")
    for entry in array(lead["hard_failures"], "lead.hard_failures"):
        object_keys(entry, {"story_id", "problem", "evidence"}, "lead hard failure")
        story_id = nonempty(entry["story_id"], "lead hard failure.story_id")
        require(story_id in story_ids, f"lead hard failure: unknown story {story_id}")
        nonempty(entry["problem"], "lead hard failure.problem")
        nonempty(entry["evidence"], "lead hard failure.evidence")
        failures.append(f"{story_id}: lead hard failure: {entry['problem']}")
    decided: set[tuple[str, str, str, int]] = set()
    for entry in array(lead["adjudications"], "lead.adjudications"):
        object_keys(entry, {"story_id", "reviewer_role", "source", "index",
                           "decision", "reason", "evidence"}, "adjudication")
        story_id = nonempty(entry["story_id"], "adjudication.story_id")
        role = nonempty(entry["reviewer_role"], "adjudication.reviewer_role")
        source = nonempty(entry["source"], "adjudication.source")
        index = integer(entry["index"], "adjudication.index", 0)
        key = (story_id, role, source, index)
        require(key in allegations and key not in decided,
                f"unknown/duplicate adjudication: {key}")
        decided.add(key)
        require(entry["decision"] in ("upheld", "dismissed"),
                f"{key}: unknown adjudication decision")
        nonempty(entry["reason"], "adjudication.reason")
        nonempty(entry["evidence"], "adjudication.evidence")
        if entry["decision"] == "upheld":
            failures.append(f"{story_id}: upheld {role}/{source}/{index}")
    require(decided == allegations,
            f"unresolved blocking issues/hard failures: {sorted(allegations - decided)}")
    recorded: set[tuple[str, str]] = set()
    for entry in array(lead["disagreements"], "lead.disagreements"):
        object_keys(entry, {"story_id", "metric", "reason", "evidence"}, "disagreement")
        key = (nonempty(entry["story_id"], "disagreement.story_id"),
               nonempty(entry["metric"], "disagreement.metric"))
        require(key in disputes and key not in recorded,
                f"unknown/duplicate disagreement record: {key}")
        recorded.add(key)
        nonempty(entry["reason"], "disagreement.reason")
        nonempty(entry["evidence"], "disagreement.evidence")
    require(recorded == disputes, f"unresolved score disagreements: {sorted(disputes - recorded)}")
    return failures


def evaluate_manifest(path: Path) -> dict[str, Any]:
    """Validate one immutable evidence manifest and compute its story outcomes."""
    data = path.read_bytes()
    manifest = parse_json(data, str(path))
    object_keys(manifest, {"schema_version", "kind", "round", "version", "stories",
                           "reviews", "lead"}, "manifest")
    require(type(manifest["schema_version"]) is int and manifest["schema_version"] == 1,
            "unsupported schema_version")
    require(manifest["kind"] in ("baseline", "candidate"), "unknown run kind")
    round_number = integer(manifest["round"], "round", 0)
    require((manifest["kind"] == "baseline" and round_number == 0)
            or (manifest["kind"] == "candidate" and round_number >= 1),
            "baseline round must be 0; candidate rounds start at 1")
    base = path.parent
    _, version_hash, _ = file_reference(manifest["version"], base, "version")
    stories: dict[str, dict[str, str]] = {}
    used_files: set[Path] = set()
    used_hashes: set[str] = set()
    used_briefs: set[str] = set()
    for story in array(manifest["stories"], "stories", 2):
        story_path, digest, _ = file_reference(story, base, "story", {"id", "brief"})
        story_id = nonempty(story["id"], "story.id")
        require(story_id not in stories, f"duplicate story ID: {story_id}")
        require(story_path not in used_files and digest not in used_hashes,
                f"duplicate story file/content: {story_id}")
        used_files.add(story_path)
        used_hashes.add(digest)
        _, brief_hash, _ = file_reference(story["brief"], base, f"{story_id}.brief")
        require(brief_hash not in used_briefs, "two distinct story briefs required per round")
        used_briefs.add(brief_hash)
        stories[story_id] = {"sha256": digest, "brief_sha256": brief_hash}
    roles: set[str] = set()
    reviews_by_story: dict[str, list[dict[str, Any]]] = {story: [] for story in stories}
    allegations: set[tuple[str, str, str, int]] = set()
    for reference in array(manifest["reviews"], "reviews", 3):
        review_path, digest, raw = file_reference(reference, base, "review file", {"role"})
        role = nonempty(reference["role"], "review.role")
        require(role not in roles, f"duplicate reviewer role/re-evaluation: {role}")
        require(review_path not in used_files and digest not in used_hashes,
                "duplicate/reused review file")
        roles.add(role)
        used_files.add(review_path)
        used_hashes.add(digest)
        document = object_keys(parse_json(raw, str(review_path)),
                               {"reviewer_role", "reviews"}, "review document")
        require(document["reviewer_role"] == role, f"reviewer role mismatch: {role}")
        seen: set[str] = set()
        for review in array(document["reviews"], f"{role}.reviews", 2):
            validate_review(review, role)
            story_id = review["story_id"]
            require(story_id in stories and story_id not in seen,
                    f"{role}: unknown/duplicate story ID: {story_id}")
            seen.add(story_id)
            reviews_by_story[story_id].append({"role": role, **review})
            for index, issue in enumerate(review["issues"]):
                if issue["severity"] == "blocker":
                    allegations.add((story_id, role, "issues", index))
            for index, _ in enumerate(review["hard_failures"]):
                allegations.add((story_id, role, "hard_failures", index))
        require(seen == set(stories), f"{role}: missing story review")
    failures: list[str] = []
    disputes: set[tuple[str, str]] = set()
    results = []
    for story_id, reviews in reviews_by_story.items():
        totals = [review["total"] for review in reviews]
        dimension_means = {key: sum(r["scores"][key] for r in reviews) / 3
                           for key in DIMENSIONS}
        if sum(totals) < 85 * 3:
            failures.append(f"{story_id}: mean total below 85")
        for review in reviews:
            if review["total"] < 80:
                failures.append(f"{story_id}: {review['role']} total below 80")
        if max(totals) - min(totals) > 10:
            disputes.add((story_id, "total"))
        for key, maximum in DIMENSIONS.items():
            values = [r["scores"][key] for r in reviews]
            # Integer cross-products avoid rounding at exact threshold boundaries.
            if sum(values) * 10 < maximum * 3 * 7:
                failures.append(f"{story_id}: {key} mean below 70 percent")
            if (max(values) - min(values)) * 10 > maximum * 3:
                disputes.add((story_id, key))
        results.append({"id": story_id, **stories[story_id],
                        "reviewer_totals": {r["role"]: r["total"] for r in reviews},
                        "mean_total": sum(totals) / 3,
                        "dimension_means": dimension_means})
    failures.extend(adjudicate(manifest["lead"], set(stories), allegations, disputes))
    return {"manifest": str(path.resolve()), "manifest_sha256": hashlib.sha256(data).hexdigest(),
            "round": round_number, "kind": manifest["kind"], "version_sha256": version_hash,
            "passed": not failures, "failures": failures, "stories": results,
            "reviewer_roles": sorted(roles), "lead": manifest["lead"]["name"]}


def discover_manifests(inputs: list[Path]) -> list[Path]:
    paths: list[Path] = []
    seen: set[Path] = set()
    for value in inputs:
        if value.is_dir():
            direct = value / "manifest.json"
            found = [direct] if direct.is_file() else sorted(value.rglob("manifest.json"))
            require(bool(found), f"no manifest.json found in {value}")
        else:
            found = [value]
        for path in found:
            resolved = path.resolve()
            require(resolved not in seen, f"manifest supplied more than once: {resolved}")
            seen.add(resolved)
            paths.append(resolved)
    require(bool(paths), "no run manifests supplied")
    return paths


def evaluate_runs(inputs: list[Path]) -> dict[str, Any]:
    """Audit all runs. Input order does not matter; explicit round numbers do."""
    report: dict[str, Any] = {"passed": False, "required_consecutive_passes": REQUIRED_STREAK,
                              "consecutive_passes": 0, "version_sha256": None,
                              "errors": [], "rounds": []}
    try:
        paths = discover_manifests(inputs)
    except (EvidenceError, OSError, ValueError) as exc:
        report["errors"].append(str(exc))
        return report
    for path in paths:
        try:
            report["rounds"].append(evaluate_manifest(path))
        except (EvidenceError, OSError, ValueError) as exc:
            report["errors"].append(f"{path}: {exc}")
    report["rounds"].sort(key=lambda run: run["round"])
    seen_rounds: set[int] = set()
    seen_ids: set[str] = set()
    seen_hashes: set[str] = set()
    seen_briefs: set[str] = set()
    expected_round = 1
    streak = 0
    version = None
    for run in report["rounds"]:
        number = run["round"]
        if number in seen_rounds:
            report["errors"].append(f"duplicate round number: {number}")
        seen_rounds.add(number)
        if run["kind"] == "candidate":
            if number != expected_round:
                report["errors"].append(f"candidate round gap/order: expected {expected_round}, got {number}")
            expected_round = number + 1
        for story in run["stories"]:
            if story["id"] in seen_ids:
                report["errors"].append(f"reused story ID: {story['id']}")
            if story["sha256"] in seen_hashes:
                report["errors"].append(f"reused story content: {story['id']}")
            if story["brief_sha256"] in seen_briefs:
                report["errors"].append(f"reused story brief: {story['id']}")
            seen_ids.add(story["id"])
            seen_hashes.add(story["sha256"])
            seen_briefs.add(story["brief_sha256"])
        if run["kind"] == "baseline":
            run["consecutive_passes"] = 0
            continue
        if version != run["version_sha256"]:
            streak = 0
            version = run["version_sha256"]
        streak = streak + 1 if run["passed"] else 0
        run["consecutive_passes"] = streak
    # Never present a validated streak when any evidence/history is unverified.
    report["consecutive_passes"] = streak if not report["errors"] else 0
    report["version_sha256"] = version
    report["passed"] = not report["errors"] and streak >= REQUIRED_STREAK
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("runs", nargs="+", type=Path,
                        help="run directories, manifest files, or evidence parent directories")
    args = parser.parse_args(argv)
    report = evaluate_runs(args.runs)
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
