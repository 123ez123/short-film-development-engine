#!/usr/bin/env python3
"""冻结正文并汇总独立评审；只使用 Python 标准库。

JSON schema（所有 ID 均为非空字符串；布尔值不能充当整数）：
  fingerprint:
    {schema_version:1, algorithm:"sha256", fingerprint:HEX64,
     files:{相对正式文件路径:HEX64}}
    fingerprint 是按路径排序的 files 紧凑 JSON（UTF-8）的 SHA-256。
  frozen-stories.json:
    {schema_version:1, algorithm:"sha256", files:{相对 .md 路径:HEX64}}
    收录 stories/、packets/ 中全部递归 .md 文件，不记录绝对路径。
  manifest.json:
    {mode:"development"|"qualification", candidate_fingerprint:HEX64,
     sequence?:INT,
     stories:[{id:STR, version:"baseline"|"candidate", brief_id:STR,
               pair_id:STR|null}], unresolved_issues:[任意非空问题描述],
     candidate_behavior_regression?:BOOL,
     adjudications?:[{story_id:STR, reviewer_id:STR,
       kind:"core_failure"|"brief_violation"|"originality_high_risk",
       root_id?:STR, decision:"confirmed"|"dismissed", evidence:STR,
       verified_by:STR, independent:true}]}
    root_id 只用于 core_failure；核证者不能是三位评委之一。
  reviews/{reviewer_id}.json（恰好三份；文件名必须匹配 ID）：
    {reviewer_id:STR, scores:[{story_id:STR,
      dimensions:[INT,INT,INT,INT,INT,INT,INT,INT],
      core_failures:[独立根因ID], brief_violation:BOOL,
      originality_high_risk:BOOL, evidence:[{scene:STR,quote:STR,issue:STR}],
      confidence:"high"|"medium"|"low"}],
     preferences:[{pair_id:STR,preferred_story_id:STR|"tie",reason:STR}]}
    dimensions 对应满分 [10,10,15,15,15,15,10,10]；每人每篇一次。
    qualification 每人每对一次偏好；development 可省略 preferences，
    若提供则每人必须覆盖该轮全部完整配对；不完整开发配对不统计偏好。
  scores-summary.json:
    {schema_version:1, mode:STR, sequence:INT|null, candidate_fingerprint:HEX64,
     actual_fingerprint:HEX64, fingerprint_matches:BOOL,
     frozen_verified:BOOL|null, reviewers:[STR], stories:[{
       story_id:STR,version:STR,brief_id:STR,pair_id:STR|null,
       scores:[{reviewer_id:STR,dimensions:[INT],raw_total:INT,
                core_failures:[STR],cap:INT|null,final_total:INT,
                brief_violation:BOOL,originality_high_risk:BOOL,
                evidence:[OBJ],confidence:STR}],
       median:INT,minimum:INT,passed:BOOL,raw_flags:[OBJ],pending_flags:[OBJ],
       confirmed_flags:[OBJ],dismissed_flags:[OBJ],confirmed_core_failures:[STR]}],
     pairs:[{pair_id:STR,baseline_story_id:STR,candidate_story_id:STR,
             votes:{baseline:INT,candidate:INT,tie:INT},
             majority_preference:"baseline"|"candidate"|"tie"|null}],
     candidate_pass_count:INT,candidate_preference_wins:INT,
     confirmed_core_failure_counts:{baseline:INT,candidate:INT},
     unresolved_issues:[ANY],candidate_behavior_regression:BOOL|null,
     behavior_regression_status:"unknown"|"reported_absent"|"reported_present",
     qualification_pass:BOOL,
     blocking_reasons:[STR]}
  release-check stdout（不改写独立的交付文件，可由调用者重定向归档）：
    {schema_version:1,release_pass:BOOL,final_fingerprint:HEX64,
     rounds:[{directory:绝对路径,sequence:INT,summary_sha256:HEX64,
       candidate_fingerprint:HEX64,actual_fingerprint:HEX64,
       qualification_pass:BOOL,candidate_pass_count:INT,
       candidate_preference_wins:INT,brief_ids:[STR]}],blocking_reasons:[STR]}
    必须按时间顺序给出紧邻的三轮；sequence 必须相差 1，简报集合互斥。
    每轮重新执行 summarize；当前正式文件与三轮候选指纹必须完全一致。
    本命令核验调用者提供的紧邻三轮，历史完整性仍由负责人归档记录证明。

任何评委的旗标都必须逐项独立核证；没有核证记录时保留待处理状态。
原始评语、原始分和根因封顶始终保留，核证不会重写评委分数。
类型系统性退步等负责人判断写入 unresolved_issues；本工具不冒充文本复核。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path


DIMENSION_MAXIMA = (10, 10, 15, 15, 15, 15, 10, 10)
ROOT = Path(__file__).resolve().parents[1]
HEX64 = re.compile(r"[0-9a-f]{64}\Z")


class EvaluationError(ValueError):
    """输入不完整、不一致或冻结证据被修改。"""


def require(condition, message):
    if not condition:
        raise EvaluationError(message)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def load_json(path):
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f"{path}: JSON 字段重复：{key}")
            result[key] = value
        return result
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EvaluationError(f"无法读取 JSON {path}: {exc}") from exc


def write_json(path, value, exclusive=False):
    with Path(path).open("x" if exclusive else "w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fingerprint(root=ROOT):
    root = Path(root)
    require((root / "SKILL.md").is_file(), "缺少 SKILL.md")
    require(not (root / "SKILL.md").is_symlink(), "SKILL.md 不允许符号链接")
    paths = [root / "SKILL.md"]
    for dirname in ("references", "tools"):
        directory = root / dirname
        require(directory.is_dir(), f"缺少 {dirname}/")
        require(not directory.is_symlink(), f"正式目录不允许符号链接：{dirname}/")
        for path in directory.rglob("*"):
            relative = path.relative_to(root)
            if "__pycache__" in relative.parts or path.suffix == ".pyc":
                continue
            require(not path.is_symlink(), f"正式文件不允许符号链接：{relative}")
            if path.is_file():
                paths.append(path)
    files = {path.relative_to(root).as_posix(): file_hash(path)
             for path in sorted(paths)}
    require("tools/evaluate_iteration.py" in files, "指纹必须包含评估工具自身")
    encoded = json.dumps(files, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    return {"schema_version": 1, "algorithm": "sha256", "files": files,
            "fingerprint": hashlib.sha256(encoded).hexdigest()}


def markdown_files(directory):
    directory = Path(directory)
    files = {}
    for dirname in ("stories", "packets"):
        base = directory / dirname
        require(not base.is_symlink(), f"不允许符号链接：{base}")
        if not base.exists():
            continue
        require(base.is_dir(), f"不是目录：{base}")
        for path in base.rglob("*"):
            require(not path.is_symlink(), f"正文目录不允许符号链接：{path}")
            if path.is_file() and path.suffix == ".md":
                files[path.relative_to(directory).as_posix()] = file_hash(path)
    return dict(sorted(files.items()))


def freeze(directory):
    directory = Path(directory)
    require(not (directory / "frozen-stories.json").exists(), "冻结清单已存在，拒绝覆盖")
    files = markdown_files(directory)
    require(files, "stories/、packets/ 中没有可冻结的 .md 正文")
    result = {"schema_version": 1, "algorithm": "sha256", "files": files}
    write_json(directory / "frozen-stories.json", result, exclusive=True)
    return result


def verify(directory):
    directory = Path(directory)
    saved = load_json(directory / "frozen-stories.json")
    require(isinstance(saved, dict) and saved.get("schema_version") == 1
            and saved.get("algorithm") == "sha256", "冻结清单格式错误")
    files = saved.get("files")
    require(isinstance(files, dict) and files, "冻结清单没有文件")
    for name, digest in files.items():
        path = Path(name)
        require(not path.is_absolute() and ".." not in path.parts
                and len(path.parts) >= 2 and path.parts[0] in ("stories", "packets")
                and path.suffix == ".md" and isinstance(digest, str)
                and HEX64.fullmatch(digest), f"冻结清单条目无效：{name}")
    actual = markdown_files(directory)
    missing = sorted(files.keys() - actual.keys())
    added = sorted(actual.keys() - files.keys())
    changed = sorted(name for name in files.keys() & actual.keys() if files[name] != actual[name])
    require(not (missing or added or changed),
            f"冻结核验失败：缺失={missing}；新增={added}；修改={changed}")
    return {"verified": True, "file_count": len(files)}


def validate_manifest(manifest):
    require(isinstance(manifest, dict), "manifest 必须是对象")
    mode = manifest.get("mode")
    require(mode in ("development", "qualification"), "mode 必须为 development/qualification")
    digest = manifest.get("candidate_fingerprint")
    require(isinstance(digest, str) and HEX64.fullmatch(digest), "candidate_fingerprint 必须是 SHA256")
    require(isinstance(manifest.get("unresolved_issues"), list), "unresolved_issues 必须是数组")
    if "sequence" in manifest:
        require(type(manifest["sequence"]) is int, "sequence 必须是整数")
    if "candidate_behavior_regression" in manifest:
        require(type(manifest["candidate_behavior_regression"]) is bool,
                "candidate_behavior_regression 必须为布尔值")
    rows = manifest.get("stories")
    require(isinstance(rows, list) and rows, "manifest stories 必须为非空数组")
    stories, grouped = {}, defaultdict(list)
    for story in rows:
        require(isinstance(story, dict), "story 必须是对象")
        sid = story.get("id")
        require(nonempty(sid) and sid != "tie" and sid not in stories, f"故事 ID 无效或重复：{sid}")
        require(story.get("version") in ("baseline", "candidate"), f"{sid}: version 无效")
        require(nonempty(story.get("brief_id")), f"{sid}: 缺少 brief_id")
        require("pair_id" in story and (story["pair_id"] is None or nonempty(story["pair_id"])),
                f"{sid}: pair_id 必须是非空字符串或 null")
        if story["pair_id"] is not None:
            grouped[story["pair_id"]].append(story)
        stories[sid] = story
    pairs = {}
    for pair_id, members in grouped.items():
        complete = len(members) == 2 and {s["version"] for s in members} == {"baseline", "candidate"}
        require(mode == "development" or complete, f"{pair_id}: 必须恰有一篇 baseline 和一篇 candidate")
        if complete:
            require(len({s["brief_id"] for s in members}) == 1, f"{pair_id}: 配对简报不一致")
            pairs[pair_id] = {s["version"]: s["id"] for s in members}
        else:
            require(len(members) == 1, f"{pair_id}: 开发轮不允许含糊或重复配对")
    if mode == "qualification":
        require(len(stories) == 12 and len(pairs) == 6, "正式验收必须恰好 12 篇、6 对")
        require(all(s["pair_id"] is not None for s in stories.values()), "正式验收缺少配对")
        brief_counts = Counter(stories[p["candidate"]]["brief_id"] for p in pairs.values())
        require(len(brief_counts) == 3 and set(brief_counts.values()) == {2},
                "正式验收必须是 3 个简报，每个简报 2 对")
    return stories, pairs


def validate_reviews(directory, stories, pairs, mode):
    paths = sorted((Path(directory) / "reviews").glob("*.json"))
    require(len(paths) == 3, "必须恰有三份独立评委 JSON")
    reviews, reviewer_ids = [], set()
    for path in paths:
        review = load_json(path)
        require(isinstance(review, dict), f"{path.name}: 评审必须是对象")
        rid = review.get("reviewer_id")
        require(nonempty(rid) and rid not in reviewer_ids, "评委 ID 无效或重复")
        require(path.stem == rid, f"评审文件名必须匹配 reviewer_id：{path.name}")
        reviewer_ids.add(rid)
        require(isinstance(review.get("scores"), list), f"{rid}: scores 必须为数组")
        seen = set()
        for score in review["scores"]:
            require(isinstance(score, dict), f"{rid}: score 必须为对象")
            sid = score.get("story_id")
            require(isinstance(sid, str) and sid in stories and sid not in seen,
                    f"{rid}: 故事无效或重复：{sid}")
            seen.add(sid)
            dims = score.get("dimensions")
            require(isinstance(dims, list) and len(dims) == 8
                    and all(type(value) is int and 0 <= value <= maximum
                            for value, maximum in zip(dims, DIMENSION_MAXIMA)),
                    f"{rid}/{sid}: 八维分数必须是规定范围内的整数")
            roots = score.get("core_failures")
            require(isinstance(roots, list) and all(nonempty(root) for root in roots)
                    and len(roots) == len(set(roots)), f"{rid}/{sid}: 根因 ID 无效或重复")
            for flag in ("brief_violation", "originality_high_risk"):
                require(type(score.get(flag)) is bool, f"{rid}/{sid}: {flag} 必须为布尔值")
            evidence = score.get("evidence")
            require(isinstance(evidence, list) and all(isinstance(item, dict)
                    and all(nonempty(item.get(key)) for key in ("scene", "quote", "issue"))
                    for item in evidence), f"{rid}/{sid}: evidence 格式无效")
            require(not (roots or score["brief_violation"] or score["originality_high_risk"])
                    or evidence, f"{rid}/{sid}: 严重问题必须附正文证据")
            require(score.get("confidence") in ("high", "medium", "low"), f"{rid}/{sid}: confidence 无效")
        require(seen == set(stories), f"{rid}: 未完整评审所有故事，缺少 {sorted(set(stories) - seen)}")
        prefs = review.get("preferences", [])
        require(isinstance(prefs, list), f"{rid}: preferences 必须为数组")
        seen_pairs = set()
        for pref in prefs:
            require(isinstance(pref, dict), f"{rid}: 偏好必须为对象")
            pid = pref.get("pair_id")
            require(isinstance(pid, str) and pid in pairs and pid not in seen_pairs,
                    f"{rid}: 偏好配对无效或重复：{pid}")
            seen_pairs.add(pid)
            require(pref.get("preferred_story_id") in (*pairs[pid].values(), "tie"),
                    f"{rid}/{pid}: 偏好必须属于该配对或 tie")
            require(nonempty(pref.get("reason")), f"{rid}/{pid}: 缺少偏好理由")
        if mode == "qualification" or prefs:
            require(seen_pairs == set(pairs), f"{rid}: 配对偏好不完整")
        reviews.append(review)
    # 开发轮可以全部省略偏好；部分评委填写会造成不完整多数票，直接报错。
    require(not any(r.get("preferences") for r in reviews)
            or all(len(r.get("preferences", [])) == len(pairs) for r in reviews),
            "三位评委的配对偏好必须完整一致")
    return reviews


def score_flags(score, reviewer_id):
    flags = [{"reviewer_id": reviewer_id, "kind": "core_failure", "root_id": root}
             for root in score["core_failures"]]
    flags += [{"reviewer_id": reviewer_id, "kind": kind}
              for kind in ("brief_violation", "originality_high_risk") if score[kind]]
    return flags


def flag_key(story_id, flag):
    return story_id, flag["reviewer_id"], flag["kind"], flag.get("root_id")


def summarize(directory, root=ROOT):
    directory = Path(directory)
    manifest = load_json(directory / "manifest.json")
    stories, pairs = validate_manifest(manifest)
    reviews = validate_reviews(directory, stories, pairs, manifest["mode"])
    flags = {flag_key(s["story_id"], flag): flag for review in reviews
             for s in review["scores"] for flag in score_flags(s, review["reviewer_id"])}
    adjudications = manifest.get("adjudications", [])
    require(isinstance(adjudications, list), "adjudications 必须为数组")
    decisions = {}
    reviewer_ids = {r["reviewer_id"] for r in reviews}
    for item in adjudications:
        require(isinstance(item, dict), "核证必须为对象")
        require(all(nonempty(item.get(k)) for k in ("story_id", "reviewer_id", "kind")), "核证缺少身份字段")
        require(item["kind"] != "core_failure" or nonempty(item.get("root_id")), "核心核证缺少根因 ID")
        require(item["kind"] == "core_failure" or "root_id" not in item, "非核心核证不能含 root_id")
        key = flag_key(item["story_id"], item)
        require(key in flags and key not in decisions, "核证未对应原始旗标或重复")
        require(item.get("decision") in ("confirmed", "dismissed"), "核证结论无效")
        require(item.get("independent") is True and nonempty(item.get("verified_by"))
                and item["verified_by"] not in reviewer_ids, "核证必须由独立于三位评委的负责人完成")
        require(nonempty(item.get("evidence")), "独立核证必须有可追溯证据")
        decisions[key] = item
    story_summaries = []
    for sid, story in stories.items():
        scores, raw_flags, pending, confirmed, dismissed = [], [], [], [], []
        for review in reviews:
            score = next(s for s in review["scores"] if s["story_id"] == sid)
            count = len(score["core_failures"])
            cap = None if count == 0 else 69 if count == 1 else 49 if count == 2 else 39
            raw = sum(score["dimensions"])
            scores.append({**score, "reviewer_id": review["reviewer_id"], "raw_total": raw,
                           "cap": cap, "final_total": min(raw, cap) if cap is not None else raw})
            for flag in score_flags(score, review["reviewer_id"]):
                raw_flags.append(flag)
                decision = decisions.get(flag_key(sid, flag))
                if decision is None:
                    pending.append(flag)
                elif decision["decision"] == "confirmed":
                    confirmed.append({**flag, "adjudication": decision})
                else:
                    dismissed.append({**flag, "adjudication": decision})
        median = statistics.median(s["final_total"] for s in scores)
        story_summaries.append({"story_id": sid, **{k: story[k] for k in ("version", "brief_id", "pair_id")},
            "scores": scores, "median": median, "minimum": min(s["final_total"] for s in scores),
            "passed": median >= 80 and not pending and not confirmed,
            "raw_flags": raw_flags, "pending_flags": pending, "confirmed_flags": confirmed,
            "dismissed_flags": dismissed,
            "confirmed_core_failures": sorted({f["root_id"] for f in confirmed if f["kind"] == "core_failure"})})
    pair_summaries = []
    for pid, pair in sorted(pairs.items()):
        votes = {"baseline": 0, "candidate": 0, "tie": 0}
        for review in reviews:
            preference = next((p for p in review.get("preferences", []) if p["pair_id"] == pid), None)
            if preference is not None:
                choice = preference["preferred_story_id"]
                votes["tie" if choice == "tie" else "candidate" if choice == pair["candidate"] else "baseline"] += 1
        # 三票中必须至少两票支持同一版本才算多数；1:1:1 与一票加两票平局均不算胜。
        majority = next((version for version in ("baseline", "candidate") if votes[version] >= 2), None)
        if majority is None and sum(votes.values()):
            majority = "tie"
        pair_summaries.append({"pair_id": pid, "baseline_story_id": pair["baseline"],
                               "candidate_story_id": pair["candidate"], "votes": votes,
                               "majority_preference": majority})
    candidate_passes = sum(s["passed"] for s in story_summaries if s["version"] == "candidate")
    preference_wins = sum(p["majority_preference"] == "candidate" for p in pair_summaries)
    counts = {version: sum(len(s["confirmed_core_failures"]) for s in story_summaries
                           if s["version"] == version) for version in ("baseline", "candidate")}
    actual_fingerprint = fingerprint(root)["fingerprint"]
    fingerprint_matches = actual_fingerprint == manifest["candidate_fingerprint"]
    frozen_verified = None
    if (directory / "frozen-stories.json").exists():
        verify(directory)
        frozen_verified = True
    reasons = []
    if manifest["mode"] != "qualification":
        reasons.append("开发轮不计入正式验收")
    if not fingerprint_matches:
        reasons.append("候选指纹与当前正式文件不一致")
    if frozen_verified is not True:
        reasons.append("缺少正文冻结及核验记录")
    if candidate_passes < 5:
        reasons.append("候选通过少于 5 篇")
    if preference_wins < 4:
        reasons.append("多数偏好候选少于 4 对")
    if counts["candidate"] > counts["baseline"]:
        reasons.append("候选确认核心失效数多于基线")
    if any(s["pending_flags"] for s in story_summaries):
        reasons.append("存在未经独立核证的严重问题")
    if manifest["unresolved_issues"]:
        reasons.append("存在未解决问题")
    regression = manifest.get("candidate_behavior_regression")
    if regression is True:
        reasons.append("负责人报告候选存在类型系统性退步")
    result = {"schema_version": 1, "mode": manifest["mode"], "sequence": manifest.get("sequence"),
        "candidate_fingerprint": manifest["candidate_fingerprint"], "actual_fingerprint": actual_fingerprint,
        "fingerprint_matches": fingerprint_matches, "frozen_verified": frozen_verified,
        "reviewers": sorted(reviewer_ids), "stories": story_summaries, "pairs": pair_summaries,
        "candidate_pass_count": candidate_passes, "candidate_preference_wins": preference_wins,
        "confirmed_core_failure_counts": counts, "unresolved_issues": manifest["unresolved_issues"],
        "candidate_behavior_regression": regression,
        "behavior_regression_status": "unknown" if regression is None else "reported_present" if regression else "reported_absent",
        "qualification_pass": not reasons, "blocking_reasons": reasons}
    write_json(directory / "scores-summary.json", result)
    return result


def release_check(round_directories, root=ROOT):
    require(len(round_directories) == 3, "交付核验必须提供恰好三轮目录")
    directories = [Path(directory).resolve() for directory in round_directories]
    require(len(set(directories)) == 3, "交付核验目录不能重复（含同一路径的不同写法）")
    rounds, reasons, seen_briefs = [], [], set()
    previous_sequence = None
    for directory in directories:
        # 不信任已有汇总文件；重新计算分数并核验冻结正文、三份评审和正式文件指纹。
        summary = summarize(directory, root)
        sequence = summary["sequence"]
        require(type(sequence) is int, f"{directory}: 交付核验要求 manifest.sequence 整数编号")
        if previous_sequence is not None and sequence != previous_sequence + 1:
            reasons.append(f"轮次编号不连续递增：{previous_sequence} → {sequence}")
        previous_sequence = sequence
        brief_ids = {story["brief_id"] for story in summary["stories"]}
        repeated = sorted(seen_briefs & brief_ids)
        if repeated:
            reasons.append(f"跨轮简报重复：{repeated}")
        seen_briefs.update(brief_ids)
        if summary["mode"] != "qualification" or not summary["qualification_pass"]:
            reasons.append(f"{directory}: 正式验收未通过；{summary['blocking_reasons']}")
        rounds.append({"directory": str(directory), "sequence": sequence,
                       "summary_sha256": file_hash(directory / "scores-summary.json"),
                       "candidate_fingerprint": summary["candidate_fingerprint"],
                       "actual_fingerprint": summary["actual_fingerprint"],
                       "qualification_pass": summary["qualification_pass"],
                       "candidate_pass_count": summary["candidate_pass_count"],
                       "candidate_preference_wins": summary["candidate_preference_wins"],
                       "brief_ids": sorted(brief_ids)})
    # 收尾时再计算一次，避免核验过程中规则发生变化却仍输出交付通过。
    final_fingerprint = fingerprint(root)["fingerprint"]
    if any(row["actual_fingerprint"] != final_fingerprint
           or row["candidate_fingerprint"] != final_fingerprint for row in rounds):
        reasons.append("三轮与当前冻结版本的指纹不一致")
    return {"schema_version": 1, "release_pass": not reasons,
            "final_fingerprint": final_fingerprint, "rounds": rounds,
            "blocking_reasons": reasons}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("fingerprint", help="打印正式文件指纹与按文件哈希")
    for command in ("freeze", "verify", "summarize"):
        subparser = subparsers.add_parser(command)
        subparser.add_argument("--dir", required=True, type=Path)
    release_parser = subparsers.add_parser("release-check", help="重新核验同一版本连续三轮新题通过")
    release_parser.add_argument("--rounds", nargs=3, required=True, type=Path,
                                metavar=("ROUND1", "ROUND2", "ROUND3"))
    args = parser.parse_args(argv)
    try:
        if args.command == "fingerprint":
            result = fingerprint()
        elif args.command == "release-check":
            result = release_check(args.rounds)
        else:
            result = globals()[args.command](args.dir)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
        # 未通过的汇总仍然落盘，便于失败轮完整归档；退出码可以直接用于验收脚本。
        if args.command == "release-check":
            return 0 if result["release_pass"] else 1
        return 1 if args.command == "summarize" and result["mode"] == "qualification" and not result["qualification_pass"] else 0
    except (EvaluationError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
