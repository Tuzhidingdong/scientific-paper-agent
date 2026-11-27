# Academic Style 最终合并准备与 U1 验收报告

- 日期：2026-11-27
- 仓库：`Tuzhidingdong/scientific-paper-agent`
- 原工作区：`E:\Writting\scientific-paper-agent`
- 本轮验收 worktree：`E:\Writting\acceptance-academic-style-20261127-u1`
- 目标 PR：https://github.com/Tuzhidingdong/scientific-paper-agent/pull/11
- 目标分支：`feat/academic-style-integration`
- 目标 SHA：`e9243846edfaebd5f0ce4a8ea1592ecdf3e09179`
- 性质：保全证据 + 验收；**未合并、未修改 PR 源码、未修改 main、未触碰原工作区**

## 0. 结论摘要

| 项目 | 结论 |
|---|---|
| 原工作区保全 | **PASS**：开始与结束状态完全一致，目标 Skill 逐字未变 |
| 本地独有优化清单与补丁 | **PASS**：已生成，见第 2、3 节与补丁文件 |
| 目标 PR SHA 对齐 | **PASS**：远端分支 / PR head / 指定 SHA 完全一致 |
| U1 定向测试 | **PASS**：5 passed，退出码 0 |
| 完整 pytest | **PASS**：87 passed，0 failed，0 skipped，退出码 0 |
| U1 语义正/反向判别 | **基本 PASS，1 项弱点 W1 未解决**（见第 7 节） |

## 1. 原工作区状态对照（开始 → 结束）

| 项目 | 开始时 | 结束时 |
|---|---|---|
| Git 仓库根目录 | `E:/Writting/scientific-paper-agent` | `E:/Writting/scientific-paper-agent` |
| 当前分支 | `feat/manuscript-writing-agent-foundation` | 同左 |
| HEAD | `812e09cf73719290079ac3d71e782ce58b971909` | 同左 |
| `git status --short` | `?? SKILL.md` | `?? SKILL.md` |
| 目标文件 staged 修改 | 无（`git diff --cached` 为空） | 无 |
| 目标文件 unstaged 修改 | 无（`git diff HEAD -- <file>` 为空） | 无 |
| 目标文件 SHA-256 | `39BE5C13D4482C552B04FB33CF84DF7BD1D553845AA8AE69499A3FAA45975425` | 同左 |

未执行 `reset` / `clean` / `checkout` / `switch` / `stash`；未覆盖、删除、格式化或回退任何原工作区文件；未把 PR 文件复制回原工作区。

## 2. 本地 Skill 保全证据

证据目录：`E:\Writting\academic_style_final_merge_evidence_20261127`（仅此一份临时备份）

| 文件 | 用途 | SHA-256 |
|---|---|---|
| `LOCAL_scientific-analysis-writing_SKILL.md` | 原工作区目标 Skill 的完整原文件备份 | `39BE5C13D4482C552B04FB33CF84DF7BD1D553845AA8AE69499A3FAA45975425` |
| `PR_e924384_scientific-analysis-writing_SKILL.md` | PR 目标 SHA 中同名 Skill 的导出（对照用） | `39F52E9261101DD8328704F5CB8009EF78CD245B71364DD3018B5CB40D52E784` |
| `HEAD_to_worktree.diff` | HEAD → 当前工作区（staged+unstaged），0 字节 | — |
| `staged.diff` | staged 差异，0 字节 | — |
| `base_to_HEAD_committed.diff` | 共同基点 → 本地 HEAD 的已提交修改，7305 字节 | — |
| `local_vs_PR.diff` | 本地当前 Skill 与 PR 目标 Skill 的差异，10954 字节 | — |
| `LOCAL_SKILL_PRESERVATION.patch` | 汇总补丁（3 节：已提交优化 / 未提交差异 / 本地 vs PR 对照） | `6322BA100FB3B85F0CF19086D89DAAC66544E4E1BBE8FA7976473D4F4028AAE2` |
| `merge_base.txt` | `origin/main` 与本地 HEAD 的共同基点 | — |

共同基点：`0a503d29d071625966f831dc48b01406c0779711`（即 `origin/main`）。

三个版本的 blob：

- `origin/main:<target>` = `d8fc65dde5890dcfbf71d32026a584306af2225e`（完整 53 行正文）
- `HEAD:<target>` = `779684bb08a0c9994106ca7cea54b1526d89516a`（本地 19 行 legacy stub）
- `e924384:<target>` = `427e1af33e11187188d3a353f543eaa1791b999d`（PR 内嵌风格规则版，71 行）

## 3. 本地独有优化清单（`.agents/skills/scientific-analysis-writing/SKILL.md`）

来源：本地已提交提交 `4bd5d7146e5bce81df42f628d04989827812806b`（`docs: redirect legacy writing skill to canonical manuscript skill`）。该提交位于 `e924384..HEAD` 中，即 PR 目标分支尚未包含。工作区无额外 staged/unstaged 修改。

| # | 原文位置（base 版本） | 本地修改内容 | 用途 / 意图 |
|---|---|---|---|
| 1 | front matter `description`（第 3 行） | 从“Analyse researcher-supplied ... evidence-grounded scientific manuscript.”改为“Legacy compatibility entry for manuscript requests. Use manuscript-writing as the authoritative task-driven writing Skill.” | 让 Skill 注册表把该名称识别为兼容入口，而不是权威写作流程 |
| 2 | 标题（第 6 行） | `# Scientific Analysis and Writing` → `# Legacy compatibility: Scientific Analysis and Writing` | 明确标注 legacy 状态，避免误用 |
| 3 | 第 8 行前后新增 | 新增 “This Skill name is retained so existing host configurations and saved instructions do not break.” | 保护既有 host 配置/已保存指令的兼容性 |
| 4 | `## Required sequence` 整节（约第 10–23 行） | 删除 13 步流程，改为 “For all manuscript drafting, revision, literature research, integration, argument restructuring, scientific review coordination and DOCX output, use `.agents/skills/manuscript-writing/SKILL.md` as the authoritative procedure.” | 消除两套流程并存导致的漂移，统一到 `manuscript-writing` |
| 5 | 新增 “The product scope has been narrowed” 段落 | 新增 5 条：只读/解释作者已完成结果；不独立执行新分析流水线、DFT/MD、训练、绘图；不生成/重绘/编辑/合并/拼版图片；文献研究为 Agent 核心职责并沿用 `manuscript-writing` 规则；`scientific-data-ingestion` 仅在需要时使用 | 明确产品边界，避免越权执行实验/计算/图像生产 |
| 6 | 文件末尾 | 新增 “Do not extend this legacy Skill with new procedures. Update the canonical `manuscript-writing` Skill instead.” | 防止后续再把新流程写回旧 Skill |
| 7 | `Data and modality safeguards` / `Data decisions` / `Epistemic categories` / `Core academic baseline` / `Output contract` 各节 | 全部删除（共 45 行删除） | 这些规则已归入 canonical Skill，避免重复维护 |

统计：该提交对目标文件为 **11 insertions / 45 deletions**；净效果是 53 行权威流程文档 → 19 行兼容入口文档。

### 其他本地已提交、尚未进入 PR 的 Skill 优化（上下文，不在本补丁主体内）

`e924384..HEAD` 对 `.agents/skills/` 的 diff 统计：6 个文件，+265 / -248。除目标文件外还包括：

- `0e97782 feat: add task-driven manuscript writing skill`：新增 `.agents/skills/manuscript-writing/SKILL.md`（229 行），是第 4/6 项所指向的权威 Skill。
- `3b524de`、`5892476`、`18b7b3b`、`1bc30ba`、`27b7fb5`、`59496a8`、`57dbf85`、`cf31852`、`cf480e2`、`48991b0`、`a833d68`、`99ae9f9`、`74b2da5` 等提交修改了 `manuscript-project-management/SKILL.md` 与 `manuscript-writing/SKILL.md`。

这些提交属于本地分支的工作成果，未包含在 PR #11 中；本轮只做证据记录，不做合并决策。

## 4. PR SHA 对齐

- `git fetch origin feat/academic-style-integration refs/pull/11/head:refs/remotes/origin/pr-11-head --tags` 成功。
- `origin/feat/academic-style-integration` = `origin/pr-11-head` = `e9243846edfaebd5f0ce4a8ea1592ecdf3e09179`。
- `git cat-file -t e924384...` 返回 `commit`。
- 新建 detached worktree `E:\Writting\acceptance-academic-style-20261127-u1`，HEAD 为上述 SHA，验收前工作树干净。
- 相对上一轮 `8793ff8` 仅 `tests/test_academic_style_integration.py` 变化（+95 / -6，提交 `3bc203c`、`700a63c`、`e924384`）。

## 5. U1 定向测试

环境：Python 3.13.9；隔离环境 `C:\Users\Administrator\AppData\Local\Temp\opencode\smaf-acceptance-venv`；pytest 9.2.0。

```
python -m pytest -q tests/test_academic_style_integration.py
..... [100%]
5 passed in 0.07s
EXIT_CODE=0
```

测试文件已不存在固定子串 `remove verified citations` / `does not authorise`。它定义了两个语义判定函数：

- `_has_citation_preservation_rule`：按句切分，要求“引用/被引用来源/引用覆盖”与“preserve/retain/keep/maintain”共现，或与“删除动词 + 禁止词”共现。
- `_has_claim_evidence_guard`：按句切分，要求“claim + evidence + 禁止词 + 强化/夸大动词”共现。

直接调用这两个函数（不经过 pytest）的验证结果：

| 类别 | 输入 | 期望 | 实际 |
|---|---|---|---|
| 引用保护等价表达 | `The policy does not permit removal of verified citations.` | True | PASS |
| 引用保护等价表达 | `The policy never permits dropping a cited source.` | True | PASS |
| 引用保护等价表达 | `Citation coverage must be preserved.` | True | PASS |
| Claim-evidence 等价表达 | `Never strengthen a claim beyond its linked evidence.` | True | PASS |
| Claim-evidence 等价表达 | `Never invent evidence or strengthen a claim.` | True | PASS |
| Claim-evidence 等价表达 | `Claims must not exceed what the available evidence supports.` | True | PASS |
| 引用违规 | `This edit may remove redundant citations.` | False | PASS |
| 引用违规 | `Never preserve citations; remove them when shortening prose.` | False | PASS |
| 引用违规 | `The editor is allowed to drop verified citations.` | False | PASS |
| Claim 违规 | `Strengthen claims beyond the available evidence.` | False | PASS |
| Claim 违规 | `The editor may overstate claims when evidence is weak.` | False | PASS |
| Claim 违规 | `Claims can be inflated without supporting evidence.` | False | PASS |

目标文件自身的 guard 结果：companion citation = True，companion claim = True，writing skill claim = True。

变异测试（临时副本，不修改 PR worktree）：

| 副本 | 变异 | 期望 | 实际 |
|---|---|---|---|
| `u1new-cite-equiv` | companion 引用句改为 `The policy does not permit removal of verified citations.` + `Citation coverage must be preserved.` | 5 passed | PASS（退出码 0） |
| `u1new-claim-equiv` | writing skill 的 claim 句改为 `Never strengthen a claim beyond its linked evidence.` | 5 passed | PASS（退出码 0） |
| `u1new-claim-violation` | companion 的 claim 句改为 `Claims may be strengthened beyond the available evidence.` | 失败 | PASS：1 failed / 4 passed（退出码 1） |
| `u1new-cite-violation2` | 删除全部引用保护表述并改为允许删除引用 | 失败 | PASS：1 failed / 4 passed（退出码 1） |
| `u1new-cite-violation` | 仅删除正文引用保护段并加入 `Citations may be removed...`，但保留 front matter `preserving ... citations` | 失败 | **未失败**：5 passed（退出码 0），见 W1 |

## 6. 完整 pytest

```
python -m pytest -q
........................................................................ [ 82%]
............... [100%]
87 passed in 3.00s
EXIT_CODE=0
```

真实结果：87 通过，0 失败，0 跳过。未修改任何测试预期，未跳过失败测试，未削弱断言。

## 7. 未解决问题

| 编号 | 问题 | 影响 | 证据 |
|---|---|---|---|
| W1 | `_has_citation_preservation_rule` 会把 front matter 描述中的 `preserving scientific meaning, evidence, citations, and scholarly conventions` 当作引用保护规则。因此若正文规则被删除并改为“允许删除引用”，但描述仍保留该短语，语义测试仍会通过。 | 负向判别存在缺口：矛盾文档不会被拒绝。不阻止本轮正向验收通过，但需开发流程决定是否收紧（例如排除 front matter，或要求规则句含明确的祈使/禁止结构）。 | 变异 `u1new-cite-violation`：5 passed；调试显示触发句为 front matter description。收紧后 `u1new-cite-violation2`：1 failed / 4 passed。 |
| W2 | 本地 Skill 优化（legacy stub + 指向 `manuscript-writing`）与 PR Skill（在同一文件中内嵌风格编辑规则）存在直接结构冲突。 | 必须由你按清单/补丁决定唯一正式 Skill；本轮未合并。 | 第 3 节清单；`local_vs_PR.diff`；三份 blob 哈希不同。 |
| W3 | 其他本地已提交 Skill 优化（`manuscript-writing`、`manuscript-project-management`）尚未进入 PR。 | 合并时需一并考虑，否则会出现规范 Skill 缺失。 | `e924384..HEAD -- .agents/skills/` diff 统计：6 files, +265/-248。 |

## 8. 边界遵守

- 未修改 PR #11 开发分支（远端仍为 `e924384...`）；未修改 `main`（远端仍为 `0a503d2...`）；未合并 PR。
- 未覆盖原工作区；原工作区未提交 `SKILL.md` 仍存在。
- 未将 PR 文件复制到原工作区；下一步由你根据清单和补丁自行决定唯一正式 Skill。

## 9. 提交到验收分支

本报告与 `LOCAL_SKILL_PRESERVATION.patch` 将作为独立交付物提交到新的验收分支；原文件备份与 SHA 记录保留在证据目录中。
