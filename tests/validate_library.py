#!/usr/bin/env python3
from __future__ import annotations

from collections import Counter
from pathlib import Path
import sys
import yaml

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "references" / "short-film-case-library_v1.0.yaml"
REQUIRED = [
    "id", "title_en", "title_zh", "year", "medium", "primary_engine",
    "dramatic_question", "escalation_pattern", "ending_function",
    "production_profile", "reusable_principles", "anti_copy_boundary", "source_urls"
]


def fail(message: str) -> None:
    print(f"FAIL: {message}")
    raise SystemExit(1)


def main() -> int:
    with PATH.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    cases = data.get("cases")
    if not isinstance(cases, list):
        fail("cases 不是列表")
    ids = [case.get("id") for case in cases]
    if len(ids) != len(set(ids)):
        fail("案例ID重复")
    for case in cases:
        missing = [field for field in REQUIRED if field not in case or case[field] in (None, "", [])]
        if missing:
            fail(f"{case.get('id')} 缺少字段：{missing}")
        pp = case["production_profile"]
        for field in ["ai_feasibility", "main_generation_risks"]:
            if field not in pp or pp[field] in (None, "", []):
                fail(f"{case['id']} production_profile 缺少 {field}")
        if len(case["reusable_principles"]) < 3:
            fail(f"{case['id']} 可复用原则不足3条")
        if len(case["anti_copy_boundary"]) < 2:
            fail(f"{case['id']} 不可复制边界不足2条")

    live = sum(1 for case in cases if case["id"].startswith("LA-"))
    anim = sum(1 for case in cases if case["id"].startswith("AN-"))
    engines = Counter(case["primary_engine"].split("_")[0] for case in cases)
    mediums = Counter(case["medium"] for case in cases)

    print("PASS: YAML解析成功")
    print(f"PASS: {len(cases)} 个案例，ID唯一")
    print(f"PASS: 真人 {live}，动画 {anim}")
    print(f"PASS: 主发动机覆盖 {len(engines)} 类：{dict(sorted(engines.items()))}")
    print(f"PASS: 媒介分布：{dict(mediums)}")
    print("PASS: 必填字段、来源、可复用原则和不可复制边界完整")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
