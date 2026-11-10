#!/usr/bin/env python3
"""Check that a story file has the agreed sections. This is not a quality score."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

HEADINGS = ["假设", "一句话", "戏剧问题", "人物", "梗概", "节拍", "剧本", "制作自检"]


def section_body(text: str, title: str) -> str:
    pattern = rf"^##\s*{re.escape(title)}\s*$"
    match = re.search(pattern, text, flags=re.M)
    if not match:
        return ""
    rest = text[match.end() :]
    nxt = re.search(r"^##\s+", rest, flags=re.M)
    body = rest[: nxt.start()] if nxt else rest
    return body.strip()


def char_count(text: str) -> int:
    return len(re.sub(r"\s+", "", text))


def main() -> int:
    parser = argparse.ArgumentParser(description="检查故事文件是否包含约定章节")
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--strict-length", action="store_true")
    args = parser.parse_args()
    failed = False
    for path in args.paths:
        print(f"\n== {path}")
        if not path.exists():
            print("FAIL: 文件不存在")
            failed = True
            continue
        text = path.read_text(encoding="utf-8")
        missing = [title for title in HEADINGS if not section_body(text, title)]
        if missing:
            print("FAIL: 缺少或为空：" + "、".join(missing))
            failed = True
        else:
            print("PASS: 八个章节都在")
        synopsis = char_count(section_body(text, "梗概"))
        script = char_count(section_body(text, "剧本"))
        print(f"梗概字数（去空白）: {synopsis}")
        print(f"剧本字数（去空白）: {script}")
        if "电影节" in text or re.search(r"总分\s*[:：]\s*\d", text):
            print("WARN: 正文含自我评价或自评分")
        short = synopsis < 500 or script < 900
        long = synopsis > 2200 or script > 4500
        if short or long:
            message = "WARN: 篇幅偏离合同" if not args.strict_length else "FAIL: 篇幅偏离合同"
            print(message)
            if args.strict_length:
                failed = True
        ending_markers = ("结尾", "最后", "淡出", "黑场")
        script_body = section_body(text, "剧本")
        if script_body and not any(token in script_body[-180:] for token in ending_markers):
            print("WARN: 剧本末尾没有明显的结束标记，请人工确认故事是否写完")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
