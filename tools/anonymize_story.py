#!/usr/bin/env python3
"""Copy a story to an anonymous file without changing the prose."""
from __future__ import annotations

import argparse
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="复制故事正文到匿名路径")
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    text = args.source.read_text(encoding="utf-8").replace("\r\n", "\n")
    marker = "## 假设"
    start = text.find(marker)
    if start < 0:
        raise SystemExit(f"找不到章节起点：{args.source}")
    body = (
        "以下是一部短片故事的开发正文。请只根据正文和随附任务限制判断。\n\n"
        + text[start:].strip()
        + "\n"
    )
    args.dest.parent.mkdir(parents=True, exist_ok=True)
    args.dest.write_text(body, encoding="utf-8")
    print(args.dest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
