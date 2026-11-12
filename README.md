# Short Film Development Engine v2.4

一套面向3—15分钟真人、二维、三维、定格及AI写实短片的故事开发 Skill。

v2.4 已按固定门槛完成连续三轮新题材测试：六篇正式稿、十八份独立角色评分全部通过。最后三轮的实际目标片长为3—8分钟，结论限于AI文本开发验收；真人观众、买家及实拍效果尚未验证。查看 [验收报告](tests/evaluation/acceptance-report.md)、[工程检查与已知限制](tests/evaluation/delivery-checks.json) 和 [完整原始证据](tests/evaluation/runs)。

## 快速使用

按下文安装运行文件后，在支持 Skill 与子agent 的环境中调用 `short-film-development-engine`，提供题材、目标片长、媒介和制作限制。例如：

> 使用 short-film-development-engine，开发一部6分钟真人日常喜剧。主要角色最多2人、一个低成本室内场景。请自主选择原创情境，按完整流程一次交付纯剧本、开发记录和制作风险；两名独立读者检查同一初稿，收齐意见后集中响应一次。

纯剧本供阅读与后续制作；开发记录保留概念取舍、审读意见、修订依据和未验证事项。正式提交后的外部评分用于改进引擎，并从新题材重新测试。本仓库的验收分数不是一次普通创作任务必须达到的自评分目标。

安装文件与历史测试快照分开存放，具体目录见下文“安装”。运行依赖为 Python 与 PyYAML。当前工作流的实际证据见 [迭代记录](tests/evaluation/evolution-log.md)，固定测试门槛见 [验收计划](tests/evaluation/iteration-plan.md)。

## 版本迭代

v1.4 依据两篇独立生成故事及三方盲评，加入人物动机反测、普通解法铺垫、双人行动权和结尾精简检查。开发入口仍是 `SKILL.md`。当前运行记录见 `tests/evaluation/evolution-log.md`，验收计划和评分表见同目录。

v1.5 根据首轮新题材中悬疑稿的失败，强化替代办法的真实排除、帮助者的风险动机、关键人和物的末态，以及被反复强调的线索回收。版本与语言字段已移至标准 `metadata` 区域。

v1.6 修复完整案例的文本检索输出，并按实际媒介应用制作可行性检查。生成视频的限制只在对应制作方式下使用。

v1.7 补充能力与程序的状态变化检查，并在支持子agent的环境中加入正式提交前的独立读者审查。读者只看简报和初稿，作者完成一次集中响应后提交最终稿。外部验收仍由另外三名独立角色评审完成。

v1.8 依据独立审读仍遗漏关键让步动机的失败，加入高潮转向与个人赌注检查。读者先判断人物选择及观众体验，再检查技术连续性；仍保持一次审读、一次响应，正式测试后不改稿。

v1.9 根据无对白喜剧的重复节拍问题，强化中段局面变化、视觉指令含义和关键空间关系预演，保留明确有效的重复与余韵。

v2.0 将内部审读分为两个独立视角：行动与信息策略、观众与场面。两人读取同一份初稿，作者收齐后集中响应一次。重点补足主角之外的人物为何透露、隐瞒或放弃优势，以及证据对具体接收者是否有效。版本号表示工作流改变，商用质量仍由后续测试证明。

v2.1 根据情境喜剧后半段偏向温情的测试失败，把类型兑现落实到开场、中段与高潮的声画事件，并强化B读者的实际体验核对。保留人物动机与双读者的一次集中响应流程，外部评分标准不变。

v2.2 区分个人赌注与对具体他人的关系期待，将关系变化并入概念试演和现有交锋。人物个性化优先核查细节如何影响行动，取消靠新增细节数量过关的要求。双读者、一次响应与外部固定评分流程保持不变。

v2.3 将动作可推演与观看时易理解分开检查，按观众期待判断铺垫和尾声是否仍有增益。B读者保留可定位的体验损耗，作者回应其原因，不以“每个动作都有用途”替代体验判断。流程次数和外部评分保持不变。

v2.4 在已有三段类型试演中核对核心概念是否持续影响人物选择，补足异常行为关系的正文依据，并按原问题复核作者和读者已发现的核心风险。未知来源、自然转调和有效余味仍可保留；没有新增读者或复评。

### 独立测试

测试故事提交后冻结。反馈用于修改引擎，随后由独立写作 agent 用新简报生成。每轮两篇故事、三名独立上下文 AI 评审，按固定标准检验同一版本连续三轮通过。

```bash
python -m unittest discover -s tests -p 'test_*.py'
python tools/evaluate_story_runs.py tests/evaluation/runs
```

第二条命令逐项核验原稿与评分哈希，只有证据完整且达到连续通过条件时返回成功。评分体现已执行的文本开发测试，真实观众和买家反馈仍需实践验证。

v1.2 在 v1.1 的案例检索与原创性审查基础上，新增了真实原创项目压力测试后得到的五项能力：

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
├── requirements.txt
├── references/
│   ├── short-film-case-library_v1.0.yaml
│   ├── story-quality-gates.md
│   └── development-research.md
├── tools/
│   ├── query_case_library.py
│   └── evaluate_story_runs.py
├── tests/
│   ├── validate_library.py
│   ├── test_evaluate_story_runs.py
│   ├── test_query_full.py
│   └── evaluation/             # 计划、评分表、原始证据与迭代日志
└── projects/                   # 原有示例项目
```

## 原始 v1.2 示例压力测试

测试简报：开发一部4—6分钟、低对白、跨文化可理解、适合AI动画制作的原创短片；主要角色不超过2个，主要地点不超过3个；禁用梦境、突然死亡、疾病催泪、失忆、孤独机器人等快捷按钮。

五个候选中最终选择《静音楼管》。它使用“声音被封存并积压”的单一视觉与声音规则，但高潮不是能力机械反噬，而是主角主动撤销自己建立的控制系统，以释放全楼警报并救人。

完整开发材料位于 `projects/01-silent-custodian/`。

## 安装

将运行文件放在一个 Skill 目录中：

```text
<你的 skills 目录>/short-film-development-engine/
```

核心运行文件：

```text
SKILL.md
requirements.txt
references/
tools/query_case_library.py
tests/evaluation/iteration-plan.md
tests/evaluation/rubric.md
```

案例检索工具依赖Python与PyYAML，使用 `python -m pip install -r requirements.txt` 安装声明的依赖。本次验证环境为Python 3.14.5、PyYAML 6.0.3。完整仓库还包含测试与原始证据，`tests/evaluation/runs/` 和 `diagnostics/` 用于审计，安装时放在Skill目录之外，避免历史快照被发现为额外Skill。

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
```

## 当前边界

- 案例库仍为20部核心样本，并非50部全集；
- 评分只能用于比较和定位弱项，不能预测真实播放量；
- AI制作建议是前期风险判断，不能替代实际模型测试；
- 《静音楼管》是方法压力测试项目，不代表必须作为正式制作选题。
