# Short Film Development Engine v1.3

一套面向3—15分钟真人、二维、三维、定格及AI写实短片的故事开发 Skill。

当前故事方法版本是 **v1.3**（见 `SKILL.md`）。仓库由 2026 年 7 月的 v1.3 包恢复。原 README 标题写成了 v1.2，那个标签只覆盖下面列出的压力测试增量，不是另一套已完成的 v2.0。

v1.2 增量是在 v1.1 的案例检索与原创性审查基础上，加入真实原创项目压力测试后得到的五项能力：

- 候选差异矩阵，阻止“五个方案其实只是换皮”；
- 概念淘汰条件，阻止漂亮隐喻掩盖弱剧情；
- 吸引人的错误策略，让人物前期选择确实有效；
- 规则—后果台账与高潮所有权检查；
- 概念阶段AI制作闸门、声音叙事检查和压力测试协议。

## 文件结构

```text
short-film-development-engine/
├── SKILL.md
├── README.md
├── references/
│   └── short-film-case-library_v1.0.yaml
├── tools/
│   └── query_case_library.py
├── tests/
│   ├── validate_library.py
│   ├── retrieval-smoke-tests.md
│   └── original-development-test-01.md
└── projects/
    └── 01-silent-custodian/
        ├── 01-concept-development.md
        ├── 02-story-development.md
        ├── 03-screenplay.md
        └── 04-production-bridge.md
```

## 本次原创压力测试

测试简报：开发一部4—6分钟、低对白、跨文化可理解、适合AI动画制作的原创短片；主要角色不超过2个，主要地点不超过3个；禁用梦境、突然死亡、疾病催泪、失忆、孤独机器人等快捷按钮。

五个候选中最终选择《静音楼管》。它使用“声音被封存并积压”的单一视觉与声音规则，但高潮不是能力机械反噬，而是主角主动撤销自己建立的控制系统，以释放全楼警报并救人。

完整开发材料位于 `projects/01-silent-custodian/`。

## 安装

将整个目录作为一个 Skill 保留：

```text
<你的 skills 目录>/short-film-development-engine/
```

核心运行文件：

```text
SKILL.md
references/short-film-case-library_v1.0.yaml
```

## 案例库检索

```bash
python tools/query_case_library.py --list
python tools/query_case_library.py --medium 3d_animation
python tools/query_case_library.py --engine E03
python tools/query_case_library.py --keyword "规则 恐怖" --format yaml
```

## 完整性检查

```bash
python tests/validate_library.py
python tools/check_story_package.py <故事文件>
```

v1.3 在上述能力之外，增加了社会议题、群体对立与平台机制题材的开发协议（`SKILL.md` 附加协议 A）。讨论过的 v2.0 没有实现。

后续迭代记录见 `docs/ITERATION_LOG.md`。独立评审使用 `docs/RUBRIC.md`，不用技能第 17 节的自评分代替。

## 当前边界

- 案例库仍为20部核心样本，并非50部全集；
- 评分只能用于比较和定位弱项，不能预测真实播放量；
- AI制作建议是前期风险判断，不能替代实际模型测试；
- 《静音楼管》是方法压力测试项目，不代表必须作为正式制作选题。
