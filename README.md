# 短片故事开发引擎 v1.5

面向3—15分钟真人、二维、三维及AI短片的中文故事开发Skill。接收灵感或项目简报，比较概念、建立人物与因果、开发完整剧本，并交接制作判断。

当前实验与验收状态见 [iterations/index.json](iterations/index.json)。版本号不代表行业认证；内部模型评审不等同于真实专业读者、演员读本或观众测试。

## 使用

将本目录整体保留在支持Skill的环境中，按其Skill安装方式使用。Codex可将目录命名为`short-film-development-engine`，放入自己的skills目录；核心规则在[SKILL.md](SKILL.md)，需要的细则会按任务读取。

可直接提出：

> 使用短片故事开发引擎，开发一部6分钟真人短片，2名角色、1个地点，核心情绪是尴尬之后的释然。先比较几个方向，不写完整剧本。

或：

> 使用短片故事开发引擎，根据以下简报一次完成开发。自主决策，说明关键假设，交付完整可表演正文与简明制作卡。

默认分阶段开发；用户要求一次完整完成时，按已有信息作合理假设，不反复提问。事实、原创设定、编辑推导和待验证事项分开说明。

## 本轮增加的能力

- 案例工具默认输出完整的六类研究字段，完整文本模式保留全卡内容。
- 对谈判、关系与工作场景，检查压力条件、人物战术、重复对白及过度收束。
- 交付前从最终正文核对关键物件、时间单位、数量与授权状态。
- 制作风险按真人、传统动画或已选AI路线判断。真人不默认拆成15秒生成段；AI桥接按已确认的实际模型上限进行，未知参数明确保留。

这些方法的改动证据及测试边界在[迭代记录](iterations/)中，不将单个示例的解法写成通用剧情公式。

## 案例查询与检查

Python工具需要Python 3.10以上及PyYAML；本机已测PyYAML 6.0.2。依赖声明见[requirements.txt](requirements.txt)。

```bash
python3 -m pip install -r requirements.txt
python3 tools/query_case_library.py --list
python3 tools/query_case_library.py --engine E06 --format json
python3 tools/query_case_library.py --medium 3d_animation --full --format yaml
python3 tests/validate_library.py
python3 -m unittest discover -s tests -p 'test_*.py'
```

案例库目前20部，含可复用的抽象方法、不可复制边界和来源字段。艺术分析属于编辑判断；研究来源不构成模仿作品的授权，也不能证明已经排查全部相似作品。

## 如何迭代 Agent

测试故事在提交后冻结。负责人验收，再由独立实例从结构、人物对白、类型原创性分别评分，制片另评。发现问题修改Agent，以新实例重新创作验证，原稿不按评语修订。

完整开发记录见[第1轮](iterations/round-0001/acceptance.md)，评审规则见[执行政策](iterations/protocol/execution-policy.md)。每轮保存简报、原稿哈希、匿名包、评审、改动和验收并提交GitHub。

最终交付条件：同一冻结候选在三轮新题中连续通过；每轮12篇新旧配对故事、6组配对、3位独立评分者。单篇通过线与偏好门槛固定，失败轮保留。自动复核：

```bash
python3 tools/evaluate_iteration.py release-check --rounds <第一轮目录> <第二轮目录> <第三轮目录>
```

模型实例可能共享偏差，样本数量有限；通过只支持所测范围内的内部验收结论，不能预测票房、播放量或商业收益。

## 文件与范围

- `SKILL.md`：主流程与条件入口。
- `references/`：20部案例及按需读取的编辑方法。
- `tools/`、`tests/`：查询与可追溯评估工具。
- `iterations/`：实验协议、冻结输入输出、评审和验收。
- `projects/`：原恢复包已有的《静音楼管》《同一顿饭》示例，未用它们充当新题验收结果。

当前以短片完整开发为验证范围。长片、连续剧、英语本土对白、外部真人评读、真实制作效果以及实际发行结果，需要分别验证。
