# paper-structured-notes — 文献总结与结构化笔记 Skill

把真实科研论文转成「与原文章节对齐、字段齐全、逐条可回溯、可检索复用」的结构化研究笔记，
并按需产出参数核验代码与图复现对比。设计目标对应评分关注的四个问题：

- **对得上** — 笔记骨架与原文章节与论证顺序一致，不套通用摘要模板；
- **留得住** — 研究问题、数据、方法条件、主要发现、局限与**结论成立的前提条件**全部记录；
- **找得回** — 每条关键笔记带「文件|页码|章节|图表/段落」锚点 + 原文引句；
- **用得上** — 字段固定的卡片与索引、机器可判定的质检脚本、可复跑的核验代码。

## 1. 安装与加载

- 平台（Harbor）会将本目录安装为技能，入口为 `SKILL.md`；Agent 在阅读/总结论文类任务时
  按 frontmatter 中的触发词加载。
- 本地使用：把本目录作为 Agent 技能目录挂载，或直接阅读 `SKILL.md` 后按其九步工作流执行。
- 无安装依赖：包内脚本仅依赖 Python 3 标准库（`paper_inventory.py` 可选 PyMuPDF 增强）。

## 2. 运行时路径（Harbor 契约）

| 路径 | 用途 |
|---|---|
| `/input/case.json`、`/input/task.md`、`/input/*` | 任务契约（含 `output_contract`）与原始论文/材料 |
| `/app/submission/environment/resources.yaml` | 运行时环境说明（如存在，先读） |
| `/app/work` | 中间产物：`inventory.json`、`paper_map.json`、提取文本 |
| `/app/output` | 最终产物：`result.json` + `notes/` + `verification/` + `figures/` + `quality/` |

## 3. 依赖与资源清单

运行时工具（平台提供）：pdf-text-tool（按页提取）、pdf-render-tool（页面渲染）、ocr-tool（扫描件）、
scientific-python（脚本/绘图）、office-renderer（格式转换）。缺失时的降级路径见
`docs/failure_handling.md` 与 SKILL.md 第 3 节；任何环境缺项都如实记录，不谎称已运行。

包内文件（全部 UTF-8 文本）：

| 路径 | 用途 |
|---|---|
| `SKILL.md` | 技能本体：九步工作流、核心规范、异常速查、自查清单 |
| `docs/field_dictionary.md` | 17 卡片字段、知识条目、参数、核验/图对比/result 全字段定义与状态词汇 |
| `docs/evidence_anchor_spec.md` | 锚点语法 `[文件|p页码|§章节|定位]`、引句规则、诚实红线 |
| `docs/extraction_rules.md` | 数值/单位/精度、公式、术语、合并去重、冲突协议 |
| `docs/failure_handling.md` | 异常矩阵、恢复顺序、断点续跑、预算守卫、人工接管点 |
| `templates/*.json` | 卡片/节笔记/知识条目/参数/result/核验报告/图对比/任务覆盖矩阵模板 |
| `scripts/paper_inventory.py` | 输入清点 + SHA-256 + PDF 页统计（识别疑似扫描页） |
| `scripts/qc_validate.py` | 12 项机械质检，输出 pass/fail 报告 |
| `scripts/verify_example.py` | 参数核验代码模板（纯示意） |
| `examples/` | 最小调用示例：输入、任务、示意输出（均标注为示例） |
| `reports/SELFTEST.md` | 本包自测证据（真实执行记录） |

## 4. 调用方式（最小示例）

1. Agent 读 `/input/case.json` 与 `/input/task.md`（示例见 `examples/input.example.json`、
   `examples/task.example.md`），识别任务类型与 `output_contract`；
2. 按 SKILL.md 九步工作流执行：入库 → 结构地图 → 逐节笔记 → 论文卡片 → 知识索引 →
   （按需）参数核验/图复现 → 机械质检 → `result.json`；
3. 运行 `python scripts/qc_validate.py --app-output /app/output --work /app/work
   --case /input/case.json --out /app/output/quality/qc_report.json`；
4. `result.json` 保留 `output_contract` 全部字段（键名、类型、平铺到根级）并含 `case_id`，
   `status` 四选一：`success | partial | unable_to_determine | failed`。
   示意输出见 `examples/result.example.json`（明确标注为示例）。

## 5. 关键方法

- **结构地图先行**：先建立 paper_map（章节树/图表公式编号/页码/版面/语言），
  再按节增量精读——长文不整篇灌入上下文，锚点页码来自按页提取。
- **五档状态**：`reported / calculated / inferred / not_reported / uncertain`，
  显式区分「作者报告、算得、推断、未报告、无法判断」。
- **机械质检**：页码越界、引句缺失、数字未溯源、图/表号不存在、产物路径缺失、
  冲突未登记、卡片字段不完整、任务要求无覆盖矩阵等由 `qc_validate.py` 机器判定，
  输出可复核的 pass/fail 报告。
- **冲突不取舍**：同一量多处不同值全部保留并登记，标 `needs_human_review`。
- **诚实复现**：图复现级别四档（exact/numerical/approximate/unable），无原始数据绝不标 exact；
  核验缺输入列 `missing_inputs`，绝不编造数据。

## 6. 适用场景与限制

- 适用：单篇/少量论文的结构化总结、笔记、知识提取、参数核验、图复现类任务；
  中英文论文；有文本层或可 OCR 的扫描件。
- 限制：不含大规模文献库检索/综述生成；不替代人工判定（需要人工确认处显式标出）；
  扫描件与版面复杂文档的产物会被如实降级为 partial/uncertain；图内数值只能目视读取时标
  `uncertain`。

## 7. 失败处理与自查

- 异常矩阵与恢复流程见 `docs/failure_handling.md`；预算守卫（64 请求/900 秒）见其第 4 节。
- 每次运行按 SKILL.md 第 4 节清单自查；`qc_validate.py` 的每个 fail 必须修复或如实登记
  `acknowledged`，不允许删除检查项。

## 8. 维护信息

- 版本：1.2.0（2026-11-30；全节存根覆盖硬规则 + result 内联 main_result + 语言跟随任务）
- 维护者：paper-structured-notes 作者（本包随挑战提交维护）
- 变更记录：以本目录 `reports/` 下的自测报告为基线；后续迭代请同步更新 SKILL.md 的资源索引。
- 诚信声明：本包不含任何官方案例的答案、数据或预生成结果；`examples/` 与
  `scripts/verify_example.py` 均为示意，且已明确标注。
- GitHub 公开链接（加分项）：https://github.com/wlin96565-commits/paper2arm-reading10-structured-notes
  （本目录即该仓库内容；提交根 `GITHUB_URL.txt` 第一行为该链接）。
