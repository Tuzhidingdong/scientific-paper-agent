# Academic Style Integration 第二轮验收（U1/U2 修复回归）

- 日期：2026-11-27
- 目标 HEAD：`8793ff857559c9d3f909fe5be9e9e09efba88025`
- 仓库：`Tuzhidingdong/scientific-paper-agent`
- PR：https://github.com/Tuzhidingdong/scientific-paper-agent/pull/11
- 分支：`feat/academic-style-integration`
- 性质：回归验收（只测试，不开发，不改源码）

## 0. 结论总表

| 项目 | 结论 |
|---|---|
| 版本对齐 / SHA 核对 | PASS |
| U1：测试断言去固定措辞 | **FAIL** |
| U2 主写作 Skill（`scientific-analysis-writing`） | **PASS** |
| companion Skill（`academic-style-editing`） | **PASS**（非 OPTIONAL ISSUE） |
| 自动化全量 pytest | **FAIL**（1 failed, 84 passed，退出码 1） |
| 真实文字保护（30 token / 数值 / 10 模板 / 未修改段落） | **PASS** |
| 工作流 YAML / 步骤顺序 / `runtime_skill_tool_required: false` | PASS |

**总体：FAIL。** U2 已按预期修复且 companion 也可加载；但 U1 未完全达成，且同一测试文件出现新的固定字符串断言导致新增测试与全量测试失败。

## 1. 版本对齐与隔离

- `git fetch origin feat/academic-style-integration refs/pull/11/head:refs/remotes/origin/pr-11-head --tags` 成功。
- `origin/feat/academic-style-integration` = `origin/pr-11-head` = `8793ff857559c9d3f909fe5be9e9e09efba88025`，`git cat-file -t` 返回 `commit`。
- 新 detached worktree：`E:\Writting\acceptance-academic-style-20261127-fix1`，HEAD 为上述 SHA，验收前工作树干净。
- 原工作区 `E:\Writting\scientific-paper-agent` 仍为 HEAD `812e09c`，未提交 `?? SKILL.md` 完整保留；未 reset / clean / stash / 覆盖。
- 上一轮验收目录 `E:\Writting\acceptance-academic-style-20261127` 未复用、未覆盖。
- 未创建或修改本地 `feat/academic-style-integration` 分支；未修改 `main`；未合并 PR。

目标提交说明：`Clarify embedded style policy and runtime skill discovery`。相对上一轮 `5b62bd4` 的 diff 涉及：`scientific-analysis-writing/SKILL.md`、`academic-style-editing/UPSTREAM.md`、`worker-a`、`README.md`、`workflow`、`tests`（共 6 个文件，+42/-7）。

## 2. U1 验收：测试判别能力

### 2.1 现状

`tests/test_academic_style_integration.py:37-51` 现在包含：

```python
assert "remove verified citations" in skill
assert re.search(r"does not authorise.{0,80}remove verified citations", skill, re.I | re.S)
```

即：确实引入了语义正则，且当前 SKILL.md 的实际措辞可通过该正则（第 3 条测试 `test_style_contract_protects_scientific_and_bibliographic_content` 单独运行为 `1 passed`，退出码 0）。

但该测试仍先要求固定子串 `remove verified citations`，正则本身也硬编码了 `does not authorise` 和 `remove verified citations`，并未真正脱离固定措辞。

### 2.2 变异测试矩阵

在临时副本（不触碰验收 worktree）中分别变异 SKILL.md，只运行 citation 测试：

| 副本 | 变异内容 | 期望 | 实际 | 退出码 |
|---|---|---|---|---|
| `u1-baseline` | 未变异 | PASS | PASS | 0 |
| `u1-equivalent` | 改为 `SMAF must keep every verified citation: the upstream advice on citation dumping never permits dropping a cited source.`（语义等价） | PASS | **FAIL**（卡在 `assert "remove verified citations" in skill`） | 1 |
| `u1-equivalent2` | 仅把 `does not authorise` 改为 `does not permit`，保留 `remove verified citations` | PASS | **FAIL**（卡在正则） | 1 |
| `u1-polarity` | 改为 `authorises SMAF to remove verified citations`（语义反转） | FAIL | FAIL（正则返回 None） | 1 |
| `u1-negative` | 真正删除引用保护句 | FAIL | FAIL（固定子串断言失败） | 1 |

结论：

- 正向：`1 passed`，对当前文档措辞能正确通过。
- 反向：语义反转与真正删除都会失败，具备**反向判别能力**。
- 语义稳健性：等价改写会失败，**存在无意义失败**，U1 的要求 3 未达成。固定字符串断言先于正则执行，使正则在等价改写场景中根本不会运行。
- 另外，同一测试文件的第 2 条测试新增了 `assert "Never strengthen a claim beyond its linked evidence" in writing_skill`（`tests/...:30`），而目标 `scientific-analysis-writing/SKILL.md:36` 实际写的是 `Never invent evidence or strengthen a claim.`，导致新固定断言失败（见第 4 节）。这是 U1 类问题在另一处的重现。

**U1 判定：FAIL。**（citation 正则方向正确，但去固定措辞不完全；且测试文件仍有新固定断言导致整体失败。）

## 3. U2 运行时验收

### 3.1 环境

- OpenCode：`v2.2.5`
- 隔离 Python：`C:\Users\Administrator\AppData\Local\Temp\opencode\smaf-acceptance-venv`，Python 3.13.9
- 权限配置：`C:\Users\Administrator\.config\opencode\opencode.jsonc` 仅有 `shell: allow`（全局及各 agent）；无 `skill` allow/deny 规则；工作区无 `opencode.json/opencode.jsonc`。未修改任何全局配置或 Skill。

### 3.2 有效探针（全新会话，工作区根目录 = fix1 worktree）

命令要点：`opencode run --auto --model opencode-go/hy4-flash-free --title U2-runtime-probe-fix1-rooted --format json <prompt>`，进程工作目录设为 `E:\Writting\acceptance-academic-style-20261127-fix1`。会话 ID：`ses_de317c7c2ffen9TSZBQCoPYNvr`。

结果：

| 检查项 | 结果 |
|---|---|
| 当前工作目录 | `E:\Writting\acceptance-academic-style-20261127-fix1` |
| `git rev-parse --show-toplevel` | `E:/Writting/acceptance-academic-style-20261127-fix1` |
| `git rev-parse HEAD` | `8793ff857559c9d3f909fe5be9e9e09efba88025` |
| 可用 Skill 列表 | 14 项，含 `scientific-analysis-writing` 与 `academic-style-editing` |
| `skill` 权限 | 无显式规则；由注册表发现，非权限拒绝 |
| 加载来源 | `Base directory for this skill: E:\Writting\acceptance-academic-style-20261127-fix1\.agents\skills\scientific-analysis-writing`；fix1 文件 71 行，加载正文与之逐行一致 |
| 是否旧缓存 | 否。旧副本只有 54 行且无内嵌规则；fix1 为 71 行 |

`scientific-analysis-writing` 加载成功，并经会话逐字确认包含：

- 标题：`## Integrated academic style editing rules`
- 不依赖独立工具调用：`do not require a separate \`skill\`-tool invocation or another worker/session`
- companion 定位：`The companion .agents/skills/academic-style-editing/SKILL.md contains the detailed reference policy and may be read directly when available, but it is not a runtime dependency.`
- 论断/证据：`Before changing claim strength, inspect its linked evidence and claim-ledger status. Never invent evidence or strengthen a claim.`；`Do not turn an interpretation into an observation or association into causation.`
- 数值/化学/引用保护：`Never alter numerical values, ranges, significant figures, units, ... chemical formulae, oxidation states, charges, subscripts, superscripts ...`；`Preserve every citation identity and its support relationship. Do not remove verified citations ...`
- 自然度与不过度纠正：`Do not mechanically blacklist words, ban em dashes, enforce arbitrary sentence-length limits, or make technical prose artificially terse ...`；`Leave already-good passages unchanged.`；`Preserve legitimate scholarly conventions: evidence-tied hedging ...`
- 输出契约与禁止规避披露规则均在。

随后独立调用 `academic-style-editing`：**加载成功**（`<skill_content name="academic-style-editing">`，base directory 同为 fix1 worktree，`<skill_files>` 列出 LICENSE 与 UPSTREAM.md），无错误。

**U2 判定：主写作 Skill PASS；companion PASS（不是 OPTIONAL ISSUE）。**

### 3.3 无效探针（对照，避免误判）

首次以 `E:\Writting` 为工作目录运行 CLI，并把 worktree 路径当作位置参数附加在 `opencode run` 后；该参数被解析为消息文本而非工作目录。会话 `ses_de318b087ffetBNRXCTt2W6KWP` 自报 cwd `E:\Writting`，加载了顶层 19 行 legacy stub（base directory `E:\Writting\.agents\skills\scientific-analysis-writing`），无内嵌规则，且 companion 加载失败。该结果只证明**工作目录决定 Skill 来源**，不能作为对新版本 Skill 的验收结论，故不作为有效探针计入。没有把旧会话缓存内容当作新版本证据。

## 4. 自动化测试

环境：Python 3.13.9；pytest 9.2.0；PyYAML 6.0.4；jsonschema 4.26.0；ruff 0.17.6；scientific-paper-agent 0.6.0（editable 指向 fix1 worktree）。

```
python -m pytest tests/test_academic_style_integration.py -q
.F. [100%]
FAILED tests/test_academic_style_integration.py::test_style_editing_is_wired_into_worker_a_and_workflow
AssertionError: assert 'Never strengthen a claim beyond its linked evidence' in <scientific-analysis-writing SKILL.md>
1 failed, 2 passed in 0.10s
EXIT_CODE=1

python -m pytest -q
.F...................................................................... [84%]
............. [100%]
FAILED tests/test_academic_style_integration.py::test_style_editing_is_wired_into_worker_a_and_workflow
1 failed, 84 passed in 3.09s
EXIT_CODE=1
```

第 3 条 citation 测试单独运行通过；第 1 条上游 pin 测试通过；第 2 条因固定断言失败。其余 84 条测试通过。

PyYAML 工作流检查（`smaf_workflow_check_fix1.py`，退出码 0）：

```
YAML_PARSE=OK
workflow_id=manuscript_project version=0.6.0
step_count=18
execute_requested_scope_index=9
academic_style_editing_index=10
apply_core_academic_baseline_index=12
after_execute_requested_scope=True
before_apply_core_academic_baseline=True
runtime_skill_tool_required=False
role=worker_a
mode=in_session_within_existing_worker_a_task
policy_reference=.agents/skills/academic-style-editing/SKILL.md
effective_rules_embedded_in=.agents/skills/scientific-analysis-writing/SKILL.md
RESULT=PASS
```

三项工作流要求（在 `execute_requested_scope` 之后、在 `apply_core_academic_baseline` 之前、`runtime_skill_tool_required` 为 false）均满足。步骤中的 `skill:` 字段已改为 `policy_reference` + `effective_rules_embedded_in`，与 U2 内嵌规则方案一致。

## 5. 真实文字测试（TEST-ONLY）

脚本：`smaf_style_acceptance_check_fix1.py`，退出码 0。所有数值、引用、化学式均为虚构 TEST-ONLY 值。

| 检查 | 结果 |
|---|---|
| 30 项保护 token（化学式/上下标/电荷、数值单位有效数字、样品名、实验与计算条件、统计数据、方程变量、引用编号、交叉引用、不确定性限定词） | 30/30 PASS |
| 数值多重集合前后一致 | PASS（完全相同） |
| 10 个 AI 模板表达被移除 | 10/10 PASS |
| 不机械缩短句子 | PASS：编辑段词数 161 → 126，ratio 0.783，在 0.7–1.3 区间 |
| 不删除科学限定词 | PASS：`may indicate`、`we hypothesize`、`is consistent with` 均保留 |
| 不删除引用 | PASS：`[12]`、`[15]`、`[21]` 均保留 |
| 不改变实验条件和计算参数 | PASS：`300 °C`、`5.0 MPa H₂`、`PBE0-D3/def2-TZVP`、`Gaussian 16 rev C.01` 等逐字保留 |
| 不改变化学式和符号 | PASS：`Fe₂O₃–SiO₂`、`Co²⁺`、`H₂`、`ΔG‡`、`k` 等逐字保留 |
| 不改变数据支持的论断强度 | PASS：未把解释改为观察或因果结论；限定词保留；无新数值/新引用 |
| 不对未修改段落润色 | PASS：新增 `UNTOUCHED CONTROL` 段（故意含 `In recent years`/`extensive experiments`/`pivotal role` 与 `TEST-CONTROL-X`、`[99]`、`Figure 9b`）在前后文本中逐字一致 |

## 6. 未解决问题及证据

| 编号 | 问题 | 判定 | 证据 |
|---|---|---|---|
| U1-R1 | citation 测试仍依赖固定子串 `remove verified citations`，等价改写会失败 | FAIL | 变异 `u1-equivalent` / `u1-equivalent2` 均退出码 1；失败在 `tests/...:48` 与 `:51` |
| U1-R2 | 同一测试文件第 2 条新增固定断言 `Never strengthen a claim beyond its linked evidence` 与目标写作 Skill 实际措辞不符 | FAIL（阻塞 pytest） | `tests/...:30` vs `scientific-analysis-writing/SKILL.md:36`；pytest 退出码 1 |
| U1-R3 | 语义正则仅覆盖一种句法（`does not authorise ... remove verified citations`） | 限制 | `tests/...:51`；`does not permit` 等价改写即失败 |
| ENV-1 | 工作目录不是 worktree 时会加载顶层 legacy stub，companion 也不可见 | 环境注意事项（非 PR 缺陷） | 会话 `ses_de318b087ffetBNRXCTt2W6KWP`，base directory `E:\Writting\.agents\skills\...`；有效探针 `ses_de317c7c2ffen9TSZBQCoPYNvr` 确认正确根目录可解决 |

最小修复建议（仅诊断，本轮未修改任何源码/测试）：

1. 将 `tests/test_academic_style_integration.py:30` 改为检查语义等价表述，例如同时接受 `Never invent evidence or strengthen a claim` 与 `Never strengthen a claim beyond its linked evidence`（或改用正则 `(never|do not).{0,80}strengthen a claim`）。
2. 将 citation 测试改为多模式语义匹配（例如匹配 `verified citation(s)` 与否定/保留动词组合，如 `keep|preserve|retain|do not remove|never drop` 的正则），并移除先行的固定子串断言，避免等价改写造成无意义失败；保留反转语义必须失败的反向测试。
3. 验收/使用此类 Skill 时必须把 OpenCode 工作目录设为目标 worktree 根目录；不要用把路径附加到 `opencode run` 消息的方式代替工作目录设置。

## 7. 发布信息

| 项目 | 值 |
|---|---|
| 仓库 | `Tuzhidingdong/scientific-paper-agent` |
| 报告分支 | `acceptance/academic-style-integration-20261127-fix1` |
| 报告首次提交 | `cfdbfc3f4faa208383232bde30ebd3bf04ec163a` |
| 报告链接 | https://github.com/Tuzhidingdong/scientific-paper-agent/blob/acceptance/academic-style-integration-20261127-fix1/docs/reports/ACADEMIC_STYLE_INTEGRATION_ACCEPTANCE_FIX1_20261127.md |
| 远端校验 | `git ls-remote origin refs/heads/acceptance/academic-style-integration-20261127-fix1` → `cfdbfc3f4faa208383232bde30ebd3bf04ec163a` |

仅提交本报告文件；未修改 PR #11 开发分支（仍为 `8793ff8...`），未修改 `main`（远端仍为 `0a503d2...`），未合并 PR。仓库为私有仓库，未认证的 `webfetch` 访问上述链接返回 404，但经 `git push`/`git ls-remote` 已验证分支与提交确实存在。
