#!/usr/bin/env python3
"""将已交付剧本逐字复制成匿名评审包；不改写测试故事。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random
import shutil


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--round', required=True, type=Path)
    parser.add_argument('--seed', required=True, type=int)
    args = parser.parse_args()
    folder = args.round.resolve()
    manifest = json.loads((folder / 'manifest.json').read_text())
    packet = folder / 'packets'
    packet.mkdir(exist_ok=True)
    # 仅随机呈现顺序。身份与版本只留在负责人清单，评审输入不含这些字段。
    order = manifest['stories'].copy()
    random.Random(args.seed).shuffle(order)
    view = {'stories': [], 'pairs': [], 'presentation_seed': args.seed}
    pairs: dict[str, list[str]] = {}
    for story in order:
        source = (folder / story['source']).resolve()
        source.relative_to(folder / 'stories')
        if not source.is_file():
            raise ValueError(f'故事尚未交付：{source}')
        target = packet / f"{story['id']}.md"
        # 已存在副本只能与原稿完全一致，防止复评时悄悄换稿。
        if target.exists() and target.read_bytes() != source.read_bytes():
            raise ValueError(f'匿名副本与冻结原稿不同：{target}')
        shutil.copyfile(source, target)
        view['stories'].append({
            'id': story['id'],
            'script': str(target),
            'brief_id': story['brief_id'],
            'brief': str(folder / 'briefs' / f"{story['brief_id']}.md"),
            'sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
        })
        if story.get('pair_id'):
            pairs.setdefault(story['pair_id'], []).append(story['id'])
    for pair_id, ids in sorted(pairs.items()):
        if len(ids) != 2:
            raise ValueError(f'配对不完整：{pair_id}')
        view['pairs'].append({'pair_id': pair_id, 'story_ids': ids})
    target = packet / 'review-input.json'
    serialized = json.dumps(view, ensure_ascii=False, indent=2) + '\n'
    if target.exists() and target.read_text() != serialized:
        raise ValueError('已有评审输入不同。新一批评审必须使用新目录。')
    target.write_text(serialized)
    print(target)


if __name__ == '__main__':
    main()
