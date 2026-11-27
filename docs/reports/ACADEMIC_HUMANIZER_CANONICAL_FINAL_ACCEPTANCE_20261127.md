# Academic Humanizer Canonical 最终验收报告（PR #12）

- 日期：2026-11-27
- 仓库：`Tuzhidingdong/scientific-paper-agent`
- PR：https://github.com/Tuzhidingdong/scientific-paper-agent/pull/12
- 目标分支：`feat/academic-humanizer-canonical-manuscript-writing`
- **本轮准确 HEAD SHA：`623f76d1fd0d5bf79b558336e4c6df55a203cfac`**
- Base：`feat/manuscript-writing-agent-foundation` / `812e09cf73719290079ac3d71e782ce58b971909`
- 验收 worktree：`E:\Writting\acceptance-academic-humanizer-canonical-20261127`
- 性质：验收，不开发；未修改源码、未改 PR #12、未改基础分支、未触碰原工作区、未合并 PR

> 本报告只针对 PR #12 与目标 SHA `623f76d...`。此前关于 PR #11（`e924384...`）的报告与测试结果不作为本轮结论。

## 0. 结论总表

| 项目 | 结论 |
|---|---|
| SHA 对齐 | **PASS**：远端分支 / PR #12 head / 指定 HEAD 完全一致 |
| U1 语义正/反向判别（仅规范正文） | **PASS** |
| front matter 不能掩盖正文规则缺失/矛盾 | **PASS** |
| 唯一 Skill 架构 | **PASS** |
| 全新会话 Skill 加载与 Worker A 同会话路径 | **PASS** |
| workflow YAML 检查 | **PASS** |
| 真实文字编辑保护 | **PASS** |
| U1 定向 pytest | **FAIL**（1 failed, 7 passed，退出码 1） |
| 完整 pytest | **FAIL**（12 failed, 141 passed，退出码 1；其中 11 项为基础分支既存失败，1 项为 PR 新增） |

**总体验收结论：FAIL。** PR 的语义架构与 U1 语义实现是正确的，但定向测试仍含一个固定字符串断言，且该断言与目标文档的实际措辞不一致，造成 PR 新增的测试失败；完整套件还继承基础分支 11 项既存失败。

## 1. 版本与隔离

- `git fetch origin feat/academic-humanizer-canonical-manuscript-writing refs/pull/12/head:refs/remotes/origin/pr-12-head --tags` 成功。
- 三者一致：`origin/feat/academic-humanizer-canonical-manuscript-writing` = `origin/pr-12-head` = `623f76d1fd0d5bf79b558336e4c6df55a203cfac`。
- `git cat-file -t` 返回 `commit`；HEAD 提交标题：`Test canonical Worker A and workflow wiring without a duplicate runtime Skill`。
- 新 detached worktree 验收前干净；原工作区开始与结束时均为 `E:\Writting\scientific-paper-agent`、分支 `feat/manuscript-writing-agent-foundation`、HEAD `812e09c...`、状态 `?? SKILL.md`，未触碰。
- 为区分既存失败，另建只读对照 worktree `E:\Writting\acceptance-pr12-base-812e09c`，HEAD `812e09c...`，未修改。

## 2. 测试环境

- Python：`3.13.9`
- 隔离 venv：`C:\Users\Administrator\AppData\Local\Temp\opencode\smaf-acceptance-venv`
- 关键包：pytest `9.2.0`、PyYAML `6.0.4`、jsonschema `4.26.0`、python-docx `1.2.0`、Pillow（后两者为运行基础分支测试所必需，仅装入隔离 venv，未改仓库依赖声明）

首次全量运行在收集阶段因缺少 `docx` / `PIL` 中断（`EXIT_CODE=2`）；在隔离 venv 安装 `python-docx`、`Pillow` 后重新执行，得到真实结果。未修改源码或测试。

## 3. U1 定向测试

```
python -m pytest -q tests/test_academic_style_integration.py
.F...... [100%]
FAILED tests/test_academic_style_integration.py::test_canonical_skill_contains_scoped_style_editing_policy
AssertionError: assert 'same Worker A task' in <style section>
1 failed, 7 passed in 0.13s
EXIT_CODE=1
```

失败原因：测试第 114 行仍使用固定字符串 `"same Worker A task"`；目标规范正文第 135 行写的是 `It is part of the existing Worker A writing task: do not create another worker, model session, bridge handoff, package, or runtime dependency for it.`，语义等价但字符串不匹配。这是 PR 新增的固定措辞依赖，与 U1 目标不完全一致。

测试文件中已不存在 `remove verified citations` / `does not authorise` 等旧固定断言。它使用 `_heading_section` 只取规范小节，并定义 `_has_citation_guard` / `_has_claim_evidence_guard` 做语义判定，且显式包含矛盾表达与 front matter 掩码测试。

### 3.1 直接语义探针（不经过 pytest）

调用 PR 测试模块中的 guard 函数，结果全部 PASS：

| 检查 | 期望 | 实际 |
|---|---|---|
| canonical 引用小节的 citation guard | True | PASS |
| canonical claim 小节的 claim/evidence guard | True | PASS |
| 仅 front matter 文本通过 citation guard | False | PASS |
| `The policy does not permit removal of verified citations.` | True | PASS |
| `The policy never permits dropping a cited source.` | True | PASS |
| `Citation coverage must be preserved.` | True | PASS |
| `Citations may be removed when shortening prose.` | False | PASS |
| `The editor is allowed to drop verified citations.` | False | PASS |
| `Never strengthen a claim beyond its linked evidence.` | True | PASS |
| `Never invent evidence or strengthen a claim.` | True | PASS |
| `Claims must not exceed what the available evidence supports.` | True | PASS |
| `Claims may be strengthened beyond the available evidence.` | False | PASS |
| `The editor may overstate claims when evidence is weak.` | False | PASS |
| 正规则 + 允许删除引用的矛盾文本 | False | PASS |
| 正规则 + 允许无证据强化结论的矛盾文本 | False | PASS |
| front matter 写 `Preserve citations...`、正文写 `Citations may be removed...` | False | PASS |

### 3.2 变异测试（临时副本，不改 PR worktree）

| 副本 | 变异 | 结果 |
|---|---|---|
| `pr12-base` | 未变异 | 1 failed / 7 passed（同定向测试） |
| `pr12-cite-equiv` | 规范正文引用句改为 `Citation coverage must be preserved.` + `does not permit removal...` | 仍仅原 1 项固定断言失败，无新增失败 |
| `pr12-claim-equiv` | 规范正文 claim 句改为 `Claims must not exceed what the available evidence supports.` | 仍仅原 1 项固定断言失败，无新增失败 |
| `pr12-cite-removed` | 删除规范正文引用保护并改为允许删除引用，front matter 保留 | 新增 `test_citation_guard_is_checked_only_in_normative_subsection` 失败，2 failed / 6 passed |
| `pr12-claim-contradict` | 规范正文加入 `The editor may overstate claims when evidence is weak.` | 新增 `test_claim_evidence_guard_is_checked_in_normative_subsection` 失败，2 failed / 6 passed |

结论：语义 guard 的正向等价、反向违规、矛盾表达与 front matter 不掩盖正文，均得到真实验证；唯一失败是另一处固定字符串断言。

## 4. 完整 pytest

```
python -m pytest -q
12 failed, 141 passed in 9.69s
EXIT_CODE=1
```

失败清单（PR #12 HEAD）：

1. `tests/test_academic_style_integration.py::test_canonical_skill_contains_scoped_style_editing_policy` — **PR 新增失败**（固定字符串 `"same Worker A task"`）
2. `tests/test_formatting.py::test_full_markdown_to_docx_build_with_supplied_figure_and_table`
3. `tests/test_formatting.py::test_full_docx_builder_joins_wrapped_paragraphs_and_preserves_sub_super_scripts`
4. `tests/test_formatting.py::test_figure_only_docx_is_number_agnostic_and_contains_only_figure_and_caption[3]`
5. `tests/test_formatting.py::test_figure_only_docx_is_number_agnostic_and_contains_only_figure_and_caption[4]`
6. `tests/test_literature_providers.py::test_retraction_signal_is_reported_separately`
7. `tests/test_literature_providers.py::test_supplied_bibliography_fields_missing_from_registry_are_partially_verified`
8. `tests/test_project_governance.py::test_canonical_writing_skill_defines_scoped_work_and_claim_source_boundary`
9. `tests/test_project_state.py::test_claim_reference_link_must_point_to_an_existing_audited_reference`
10. `tests/test_registries.py::test_workflow_is_request_first_and_incremental`
11. `tests/test_registries.py::test_registry_and_format_profiles_are_snapshotted_with_audit_date`
12. `tests/test_runtime_bridge.py::test_template_scope_is_preserved_in_runtime_handoff`

基础分支对照（只读 worktree `812e09c...`）：`11 failed, 134 passed`，失败项即上述第 2–12 项。因此 PR #12 相对基础分支净新增 1 项失败（第 1 项），其余 11 项为既存失败，非本 PR 引入；本轮未因这些失败修改任何源码。0 skipped。

## 5. workflow YAML 解析

`PyYAML` 解析成功：

```
YAML_PARSE=OK
workflow_id=scientific_manuscript_writing version=0.7.0
step_count=16
execute_requested_manuscript_task(9) -> academic_style_editing(10) -> independent_second_model_review(11)
deterministic_manuscript_and_docx_checks=12
role=worker_a
mode=in_session_within_existing_worker_a_task
gate=style_pass_completed_or_skipped_with_reason_and_protected_invariants_rechecked
RESULT=PASS
```

约束包含：无额外 worker/session/handoff、不超出 CR 范围、保护科研与书目不变量、不删已验证引用、不发明证据或强化结论、跳过 data-only/formatting-only/逐字保留任务、图注文本在范围内但图像内容不在范围内。`EXIT_CODE=0`。

## 6. 唯一 Skill 架构

| 检查 | 结果 |
|---|---|
| `manuscript-writing/SKILL.md` 为权威写作 Skill | PASS：含 `### Academic style editing for requested prose`、引用/论断保护小节 |
| `scientific-analysis-writing/SKILL.md` 仅兼容指向 | PASS：19 行 legacy stub，明确 `.agents/skills/manuscript-writing/SKILL.md` 为 authoritative，且 `do not extend this legacy Skill` |
| 不存在独立 `academic-style-editing/SKILL.md` | PASS：`Test-Path` = False；worktree 内仅 6 个 SKILL.md，无该目录 |
| 上游许可与版本记录 | PASS：`docs/academic-style-editing/LICENSE`、`UPSTREAM.md`；pin `Academic Humanizer 0.3.3` 与 `94b88b23703bed7df507acae7d6d5876209a0cdf` |

## 7. 全新 OpenCode 会话验证

会话 ID：`ses_de2c7199affeZF83RpZ8rDDfi4`；从 PR #12 worktree 根目录启动，`opencode run --auto --model opencode-go/hy4-flash-free --format json`。

- cwd：`E:\Writting\acceptance-academic-humanizer-canonical-20261127`
- `git rev-parse --show-toplevel`：同上；HEAD：`623f76d1fd0d5bf79b558336e4c6df55a203cfac`
- OpenCode：`v2.2.5`
- 可用 Skill 13 项，含 `manuscript-writing` 与 `scientific-analysis-writing`，不含 `academic-style-editing`
- `skill manuscript-writing` 加载成功，base directory 指向该 worktree；逐字确认含规范小节、`It is part of the existing Worker A writing task: do not create another worker, model session, bridge handoff, package, or runtime dependency for it.`、引用保护与 claim/evidence 规则
- `skill scientific-analysis-writing` 加载成功，base directory 指向该 worktree；仅兼容指向，无内嵌风格编辑规则
- `skill academic-style-editing` 返回 `Unable to load skill academic-style-editing`（预期，因为已不存在独立 Skill）
- 会话内 `git status --short` 为空；未修改文件、未安装、未改全局 Skill

Worker A 同一会话调用路径：`agents/worker-a-scientific-analyst-writer.md:30` 指示在 active Change Request 内对起草/实质修改的正文应用嵌入在 `.agents/skills/manuscript-writing/SKILL.md` 的风格编辑流程，位于同一 Worker A 任务中，不另起 worker/session；workflow 第 10 步与之对应。

## 8. 真实文字编辑证据（TEST-ONLY，全部为虚构值）

润色前：

> TEST-ONLY PASSAGE (invented values, not research data). In recent years, Fe(III) speciation in metal-organic frameworks has attracted increasing attention, and delving into their intricate coordination chemistry plays a pivotal role in catalysis. In this work, extensive experiments were performed on TEST-SAMPLE-A (Fe₂O₃–SiO₂, 0.50 wt% Fe, pH 7.4, 298.15 K, 24 h) under 300 °C and 5.0 MPa H₂, using DFT calculations at the PBE0-D3/def2-TZVP level in Gaussian 16 rev C.01. The conversion reached 87.3 ± 1.2% (n = 5, p < 0.01, 95% CI 85.1–89.5%), which paves the way for practical applications. As shown in Figure 2a and Table 1, the rate constant k = 3.7 × 10⁻³ s⁻¹, ΔG‡ = 42.1 kJ mol⁻¹, and Ea = 0.85 eV are consistent with Equation (4); these results are in agreement with [12], [15] and [21]. It should be noted that Co²⁺ may indicate a secondary pathway, and we hypothesize that this is consistent with the preliminary trend, although the mechanism remains unclear.

润色后：

> TEST-ONLY PASSAGE (invented values, not research data). For TEST-SAMPLE-A (Fe₂O₃–SiO₂, 0.50 wt% Fe, pH 7.4, 298.15 K, 24 h), the open question is how Fe(III) speciation under 300 °C and 5.0 MPa H₂ controls activity. Experiments at those conditions, combined with DFT calculations at the PBE0-D3/def2-TZVP level in Gaussian 16 rev C.01, gave a conversion of 87.3 ± 1.2% (n = 5, p < 0.01, 95% CI 85.1–89.5%). Figure 2a and Table 1 report k = 3.7 × 10⁻³ s⁻¹, ΔG‡ = 42.1 kJ mol⁻¹, and Ea = 0.85 eV; these values are consistent with Equation (4) and with [12], [15] and [21]. The Co²⁺ signal may indicate a secondary pathway; we hypothesize that this is consistent with the preliminary trend, but the mechanism remains unresolved.

确定性校验（`pr12_style_check.py`，EXIT_CODE=0）：

| 检查 | 结果 |
|---|---|
| 30 项保护 token（化学式/上下标/电荷、数值与有效数字、单位、样品、条件、统计量、变量/方程、引用、交叉引用、限定词） | 30/30 PASS |
| 数值多重集合前后一致 | PASS |
| 10 个 AI 模板表达被移除 | 10/10 PASS |
| 未引入 `prove/demonstrate/establish/confirm` 等强化动词 | PASS |
| 保留 `may indicate`、`we hypothesize`、`is consistent with` | PASS |
| 词数 161 → 126（ratio 0.783），无机械缩句 | PASS |

## 9. 未解决问题

| 编号 | 问题 | 判定 |
|---|---|---|
| P12-1 | `tests/test_academic_style_integration.py:114` 仍用固定字符串 `"same Worker A task"`，与规范正文 `part of the existing Worker A writing task` 语义等价但不匹配，造成 PR 新增 1 项失败。 | 阻塞定向测试与全量测试；建议改为语义判定或接受两种等价措辞，不应修改正文来迁就测试。 |
| P12-2 | 基础分支 `812e09c` 存在 11 项既存失败（DOCX 格式化、文献 provider、schema、registry 等）。 | 非 PR #12 引入，但使全量套件整体 FAIL；需基础分支流程处理。 |
| P12-3 | 测试环境需要额外安装 `python-docx` 与 `Pillow` 才能收集全部测试；项目 dev extras 未声明。 | 环境注意项；仅装入隔离 venv，未改仓库。 |

## 10. 边界遵守

未修改源码/测试；未改 PR #12 分支（远端仍 `623f76d...`）；未改基础分支与原工作区；未合并 PR；未把 PR 文件复制到原工作区；验收报告将提交到独立验收分支。
