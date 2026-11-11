#!/usr/bin/env python3
"""Query the Short Film Case Library.

Examples:
  python tools/query_case_library.py --list
  python tools/query_case_library.py --medium 3d_animation
  python tools/query_case_library.py --engine E03 --format yaml
  python tools/query_case_library.py --keyword "无对白 亲情" --max-results 5
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LIBRARY = ROOT / "references" / "short-film-case-library_v1.0.yaml"


def load_library(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
    except FileNotFoundError as exc:
        raise SystemExit(f"案例库不存在：{path}") from exc
    except yaml.YAMLError as exc:
        raise SystemExit(f"案例库 YAML 解析失败：{exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        raise SystemExit("案例库格式错误：缺少 cases 列表。")
    return data


def flatten_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, dict):
        return " ".join(f"{key} {flatten_text(item)}" for key, item in value.items())
    if isinstance(value, list):
        return " ".join(flatten_text(item) for item in value)
    return str(value)


def matches(case: dict[str, Any], args: argparse.Namespace) -> bool:
    if args.medium and args.medium.lower() not in str(case.get("medium", "")).lower():
        return False
    if args.engine:
        engine_query = args.engine.lower()
        engines = f"{case.get('primary_engine', '')} {case.get('secondary_engine', '')}".lower()
        if engine_query not in engines:
            return False
    if args.genre:
        genres = " ".join(case.get("genre", [])).lower()
        if args.genre.lower() not in genres:
            return False
    if args.dialogue and args.dialogue.lower() not in str(case.get("dialogue_level", "")).lower():
        return False
    if args.ai_feasibility:
        feasibility = str(case.get("production_profile", {}).get("ai_feasibility", "")).lower()
        if args.ai_feasibility.lower() not in feasibility:
            return False
    if args.keyword:
        haystack = flatten_text(case).lower()
        terms = [term.strip().lower() for term in args.keyword.split() if term.strip()]
        if not all(term in haystack for term in terms):
            return False
    return True


def compact_case(case: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": case.get("id"),
        "title": f"{case.get('title_zh')} / {case.get('title_en')}",
        "year": case.get("year"),
        "medium": case.get("medium"),
        "primary_engine": case.get("primary_engine"),
        "secondary_engine": case.get("secondary_engine"),
        "dialogue_level": case.get("dialogue_level"),
        "escalation_pattern": case.get("escalation_pattern"),
        "ending_function": case.get("ending_function"),
        "medium_advantage": case.get("medium_advantage"),
        "production_profile": case.get("production_profile"),
        "ai_feasibility": case.get("production_profile", {}).get("ai_feasibility"),
        "reusable_principles": case.get("reusable_principles"),
        "anti_copy_boundary": case.get("anti_copy_boundary"),
    }


def print_text(cases: list[dict[str, Any]], compact: bool = True) -> None:
    for item in cases:
        # 完整模式必须保留全部字段，不能只打印作品身份后就丢失正文。
        if not compact:
            print(yaml.safe_dump(item, allow_unicode=True, sort_keys=False, width=110))
            continue
        case = compact_case(item) if compact else item
        print(f"\n[{case.get('id')}] {case.get('title', item.get('title_zh'))}")
        print(f"媒介：{case.get('medium')} | 主发动机：{case.get('primary_engine')}")
        if compact:
            print(f"AI可行性：{case.get('ai_feasibility')}")
            print("可复用原则：")
            for principle in case.get("reusable_principles", []):
                print(f"  - {principle}")
            print("不可复制边界：")
            for boundary in case.get("anti_copy_boundary", []):
                print(f"  - {boundary}")
            # 与 Skill 要求的六类必读字段保持一致，便于真正交叉研究。
            for field, label in (("escalation_pattern", "升级模式"),
                                 ("ending_function", "结尾功能"),
                                 ("medium_advantage", "媒介优势"),
                                 ("production_profile", "制作画像")):
                print(f"{label}：")
                print(yaml.safe_dump(case.get(field), allow_unicode=True,
                                     sort_keys=False, width=110).rstrip())


def main() -> int:
    parser = argparse.ArgumentParser(description="检索短片故事案例知识库")
    parser.add_argument("--library", type=Path, default=DEFAULT_LIBRARY)
    parser.add_argument("--list", action="store_true", help="列出全部案例的ID、片名和媒介")
    parser.add_argument("--medium")
    parser.add_argument("--engine")
    parser.add_argument("--genre")
    parser.add_argument("--dialogue")
    parser.add_argument("--ai-feasibility")
    parser.add_argument("--keyword")
    parser.add_argument("--max-results", type=int, default=5)
    parser.add_argument("--format", choices=["text", "yaml", "json"], default="text")
    parser.add_argument("--full", action="store_true", help="输出完整案例字段")
    args = parser.parse_args()

    data = load_library(args.library)
    cases = data["cases"]

    if args.list:
        for item in cases:
            print(f"{item['id']}\t{item['title_zh']} / {item['title_en']}\t{item['medium']}")
        return 0

    selected = [item for item in cases if matches(item, args)]
    selected = selected[: max(args.max_results, 1)]
    payload = selected if args.full else [compact_case(item) for item in selected]

    if args.format == "yaml":
        print(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False, width=110))
    elif args.format == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        if not selected:
            print("没有匹配案例。请放宽条件或检查关键词。", file=sys.stderr)
            return 1
        print_text(selected, compact=not args.full)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
