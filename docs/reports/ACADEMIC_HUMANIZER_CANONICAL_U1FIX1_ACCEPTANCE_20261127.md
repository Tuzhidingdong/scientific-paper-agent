# PR #12 U1 修复后定向复验报告

- 日期：2026-11-27
- 仓库：`Tuzhidingdong/scientific-paper-agent`
- PR：https://github.com/Tuzhidingdong/scientific-paper-agent/pull/12
- 目标分支：`feat/academic-humanizer-canonical-manuscript-writing`
- **唯一验收 SHA：`38e9be146e6d0b46ef60dda1762edf152fb73bf0`**
- Base：`feat/manuscript-writing-agent-foundation` / `812e09cf73719290079ac3d71e782ce58b971909`
- 验收 worktree：`E:\Writting\acceptance-academic-humanizer-canonical-20261127-u1fix1`
- 性质：只复验测试修复；不开发、不重做未变化的运行时/编辑验收

## 0. 结论

| 项目 | 结论 |
|---|---|
| SHA 对齐 | **PASS** |
| U1 定向测试 | **PASS**：9 passed，退出码 0 |
| 完整 pytest（PR SHA） | **FAIL**：11 failed, 143 passed，退出码 1 |
| 完整 pytest（Base `812e09c`） | **FAIL**：11 failed, 134 passed，退出码 1 |
| PR 新增失败项 | **0**：PR 失败集合与基础分支完全一致 |
| U1 语义正/反向与 front matter 掩码 | **PASS** |
| 唯一 Skill 架构 | **PASS** |
| 复用上一轮证据 | 适用（仅测试文件变化） |

**总体验收：U1 修复 PASS；全量测试仍 FAIL，但失败全部来自基础分支既存问题，非 PR #12 引入。**

## 1. SHA 与隔离

- `git fetch origin feat/academic-humanizer-canonical-manuscript-writing refs/pull/12/head:refs/remotes/origin/pr-12-head --tags` 成功。
- `origin/feat/academic-humanizer-canonical-manuscript-writing` = `origin/pr-12-head` = `38e9be146e6d0b46ef60dda1762edf152fb73bf0`；`git cat-file -t` 为 `commit`。
- 新 detached worktree `E:\Writting\acceptance-academic-humanizer-canonical-20261127-u1fix1`，验收前干净；未覆盖前两轮验收 worktree。
- 原工作区 `E:\Writting\scientific-paper-agent` 未执行任何操作，开始与结束均为 HEAD `812e09c...`、状态 `?? SKILL.md`。

## 2. 环境与依赖安装

新建隔离环境：`C:\Users\Administrator\AppData\Local\Temp\opencode\smaf-u1fix1-venv`，Python `3.13.9`。

按项目已有 extras 安装（未修改依赖声明）：

```
python -m pip install -e ".[dev,validation,manuscript]"
```

实际版本：pytest `9.2.0`、PyYAML `6.0.4`、jsonschema `4.26.0`、ruff `0.17.6`、python-docx `1.2.0`、Pillow `13.0.0`、scientific-paper-agent `0.6.0`（editable）。

同一 venv 用于 PR 与 Base 对照；Base 工作区重新执行同一条安装命令后再运行测试。

## 3. U1 定向测试

```
python -m pytest -q tests/test_academic_style_integration.py
......... [100%]
9 passed in 0.08s
EXIT_CODE=0
```

相对上一轮 `623f76d...`（8 项中 1 failed / 7 passed），本轮为 9 项全部通过。

修复内容（`623f76d..38e9be1` 仅 `tests/test_academic_style_integration.py` 变化，+36/-2）：

- 新增 `_has_in_session_worker_a_rule(text)`：用语义正则识别 `existing/same/current Worker A ... task` 与“不另起 worker/session/agent”的组合，不再要求固定短语 `same Worker A task` 或 `within the same Worker A task`。
- `test_canonical_skill_contains_scoped_style_editing_policy` 改用该语义 guard。
- 新增 `test_in_session_worker_a_guard_accepts_equivalent_wording`，覆盖 3 种等价表达与 2 种违规表达。

直接调用新 guard 的结果（退出码 0）：

| 输入 | 期望 | 实际 |
|---|---|---|
| canonical 规范小节 | True | PASS |
| Worker A 文档全文 | True | PASS |
| `The existing Worker A writing task includes this style pass; do not create another worker or model session.` | True | PASS |
| `Worker A performs this editing within the current task, without a separate agent or session.` | True | PASS |
| `Worker A runs this pass in-session; no additional model session is required.` | True | PASS |
| `Start a separate worker and model session for the style pass.` | False | PASS |
| `This pass is executed outside the current Worker A task.` | False | PASS |

U1 原有引用保护与 Claim–evidence 判定在本轮仍全部通过（直接调用 guard，退出码 0）：

| 检查 | 期望 | 实际 |
|---|---|---|
| canonical 引用规范小节的 citation guard | True | PASS |
| canonical claim 规范小节的 claim/evidence guard | True | PASS |
| 仅 front matter 通过 citation guard | False | PASS |
| `does not permit removal of verified citations` / `never permits dropping a cited source` / `citation coverage must be preserved` | True | 3/3 PASS |
| `Citations may be removed...` / `allowed to drop verified citations` | False | 2/2 PASS |
| 三种 claim-evidence 等价表达 | True | 3/3 PASS |
| 两种 claim 违规表达 | False | 2/2 PASS |
| 正规则 + 允许删除引用的矛盾文本 | False | PASS |
| 正规则 + 允许无证据强化结论的矛盾文本 | False | PASS |
| front matter 写 `Preserve citations...`、正文写 `Citations may be removed...` | False | PASS |

唯一 Skill 架构测试随定向套件通过：canonical `manuscript-writing` 为权威、`scientific-analysis-writing` 仅兼容指向、不存在独立 `academic-style-editing/SKILL.md`。

## 4. 完整 pytest（PR SHA `38e9be1...`）

```
python -m pytest -q
11 failed, 143 passed in 11.68s
EXIT_CODE=1
```

失败项：

1. `tests/test_formatting.py::test_full_markdown_to_docx_build_with_supplied_figure_and_table`
2. `tests/test_formatting.py::test_full_docx_builder_joins_wrapped_paragraphs_and_preserves_sub_super_scripts`
3. `tests/test_formatting.py::test_figure_only_docx_is_number_agnostic_and_contains_only_figure_and_caption[3]`
4. `tests/test_formatting.py::test_figure_only_docx_is_number_agnostic_and_contains_only_figure_and_caption[4]`
5. `tests/test_literature_providers.py::test_retraction_signal_is_reported_separately`
6. `tests/test_literature_providers.py::test_supplied_bibliography_fields_missing_from_registry_are_partially_verified`
7. `tests/test_project_governance.py::test_canonical_writing_skill_defines_scoped_work_and_claim_source_boundary`
8. `tests/test_project_state.py::test_claim_reference_link_must_point_to_an_existing_audited_reference`
9. `tests/test_registries.py::test_workflow_is_request_first_and_incremental`
10. `tests/test_registries.py::test_registry_and_format_profiles_are_snapshotted_with_audit_date`
11. `tests/test_runtime_bridge.py::test_template_scope_is_preserved_in_runtime_handoff`

0 skipped。未跳过、屏蔽或降低任何断言。

## 5. 基础分支对照（Base `812e09c...`）

新只读 worktree：`E:\Writting\acceptance-pr12-u1fix1-base-812e09c`，同一 venv、同一 `pip install -e ".[dev,validation,manuscript]"` 方式。

```
python -m pytest -q
11 failed, 134 passed in 10.35s
EXIT_CODE=1
```

失败项与 PR SHA 的 11 项**逐项完全一致**。差异仅在通过数：PR 143 vs Base 134（+9，来自 PR 新增/修复的测试）。

| 对比 | Base `812e09c` | PR `38e9be1` | 判定 |
|---|---|---|---|
| failed | 11 | 11 | 相同 |
| passed | 134 | 143 | PR +9 |
| skipped | 0 | 0 | 相同 |
| PR 新增失败 | — | 0 | 无回归 |

因此全量套件的 11 项失败均为基础分支既存失败，不归咎于 PR #12；本轮也未因这些失败修改源码。

## 6. 可复用证据与适用范围

上一轮验收 SHA 为 `623f76d1fd0d5bf79b558336e4c6df55a203cfac`，当时已完成且本轮**未重新执行**：

- 新 OpenCode 会话从 worktree 根目录加载 Skill：会话 `ses_de2c7199affeZF83RpZ8rDDfi4`，OpenCode `v2.2.5`，`manuscript-writing` / `scientific-analysis-writing` 均从该 worktree 加载；`academic-style-editing` 不可加载。
- 唯一 Skill 架构与 Worker A 同一任务内调用路径。
- 合成英文段落真实编辑、30 项保护 token、数值多重集合、10 个 AI 模板表达、claim 强度与不确定性保留。

本轮相对 `623f76d...` 的差异：`git diff --name-only 623f76d 38e9be1` 仅 `tests/test_academic_style_integration.py`。关键源文件 blob 在两个 SHA 完全相同：

| 文件 | 623f76d / 38e9be1 blob | 相同 |
|---|---|---|
| `.agents/skills/manuscript-writing/SKILL.md` | `61caf8dd76989168f544673312ee7c796f01d06b` | 是 |
| `.agents/skills/scientific-analysis-writing/SKILL.md` | `779684bb08a0c9994106ca7cea54b1526d89516a` | 是 |
| `agents/worker-a-scientific-analyst-writer.md` | `0b98af7650e8c5ef4381f9c6d2dcfd323164ebb6` | 是 |
| `workflows/manuscript_from_results.yaml` | `c91011564f36c2958b0bc4d637c6e20d423564f5` | 是 |
| `docs/academic-style-editing/UPSTREAM.md` | `1391d701f26dd058c4eb48c7f7cd09276458fbfe` | 是 |
| `docs/academic-style-editing/LICENSE` | `a4bc177491beda92665d628d86299630ac0abefa` | 是 |

因此运行时加载来源、Skill 架构、Worker A 调用路径和真实编辑保护结论对该 SHA 仍成立。这些是**复用证据**，不是本轮重新执行；本轮只重新执行了测试与依赖安装。

## 7. 剩余阻塞与边界

| 编号 | 问题 | 归属 |
|---|---|---|
| B-1 | 11 项既存失败（DOCX 格式化、文献 provider、registry/schema、runtime bridge 等）。 | Base `812e09c`，非 PR 引入；全量套件因此仍 FAIL。 |
| B-2 | 无 PR 新增失败；U1 修复本身无剩余阻塞。 | — |

边界遵守：未修改 PR #12 源码，未修改基础分支，未触碰原工作区，未合并 PR；远端 PR 分支仍为 `38e9be1...`，base 仍为 `812e09c...`，`main` 仍为 `0a503d2...`。完成后停止，等待开发方决定后续同步。
