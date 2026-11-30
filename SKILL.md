---
name: paper-structured-notes
description: >-
  科研论文总结与结构化笔记技能：把真实论文 PDF（及随附材料）转成与原文章节结构对齐、字段齐全、
  每条论断可回溯到原文位置的可复用研究笔记，并在任务要求时产出参数核验代码与图复现对比。
  触发词：「文献总结」「文献阅读」「结构化笔记」「论文笔记」「研究笔记」「知识提取」「参数提取/核验」
  「图复现」「paper summarization」「structured research notes」「literature review notes」。
  凡需要阅读论文并产出可复用、可核验、可追溯的研究笔记的任务均可触发。
---

# 文献总结与结构化笔记（paper-structured-notes）

把「真实论文 → 结构地图 → 逐节笔记 → 论文卡片 → 知识索引 → 核验/复现 → 机械质检 → result.json」
做成一整套可重复、可独立核验的流程。四个硬指标（对应评分关注点）：

- **对得上**：笔记骨架与原文章节和论证顺序一致，不套通用摘要模板；
- **留得住**：研究问题、数据、方法条件、主要发现、局限、**结论成立的前提条件**全部记录；
- **找得回**：每条关键笔记回到原文的章节/段落/页码/图表的真实位置；
- **用得上**：可检索、可比较、可被下一次阅读或写作直接使用，机器可判定的项由脚本判定。

## 0. 运行契约（动手前必读）

- 输入：`/input/case.json`（`case_id`、任务要求、`output_contract` 全部字段）、`/input/task.md`、
  原论文 PDF 与随附材料。**必须读取实际文件内容；禁止仅凭文件名或领域标签脑补内容。**
- 先读 `/app/submission/environment/resources.yaml`（若存在），确认运行时可用工具与库；不臆测环境。
- 工作目录 `/app/work`（提取文本、中间数据）；最终产物 `/app/output`（笔记、卡片、代码、图、
  `result.json`）。
- 预算：**64 次模型请求 / 900 秒 / 每次响应 16384 token**。尽早落盘诚实的最小可用结果，
  再逐步改进；任何时刻可被中断，中断后从最后落盘步骤继续。
- 状态只用四种：`success` / `partial` / `unable_to_determine` / `failed`（按真实执行填写）。
- 铁律：**不编造任何数值、单位、页码、段落号、图表号、引用或执行状态**。页码只能来自实际提取；
  段落号只能在文本确实可分段时给出；无法精确定位时给出「最精确的页面+章节」并标 `uncertain`。

## 1. 九步工作流

每步结束都有落盘产物；括号内为该步建议请求预算。工具名以运行时实际可用为准
（scientific-python / pdf-text-tool / pdf-render-tool / ocr-tool / office-renderer）。

### Step 0 入库与契约（约 2–3 请求）
1. 读 `/input/case.json` 与 `/input/task.md`：记录 `case_id`、任务类型（总结/问答/翻译/提取/核验/
   复现/混合）、每项要求、`output_contract` 的全部字段名与类型。
2. 读 `/app/submission/environment/resources.yaml`（若存在）。
3. 运行 `python scripts/paper_inventory.py --input /input --out /app/work/inventory.json`
   （脚本在本技能目录下；用 scientific-python 或等效 python 执行；不可用则手动 ls+哈希）。
   记录每个输入文件的路径、大小、SHA-256、格式、PDF 页数。
4. 立即写出 `/app/output/result.json` 骨架（`case_id`、`status:"partial"`、契约字段占位、
   `artifacts:{}`、`notes:""`）。这是「先交可用、再迭代」的起点，之后每步更新。

### Step 1 文档取证：结构地图（约 4–6 请求）
目标产物 `/app/work/paper_map.json`：
```json
{
  "file": "paper.pdf", "page_count": 12, "layout": "single|two_column|mixed",
  "language": "zh|en|other", "text_quality": "native|ocr|mixed",
  "sections": [{"id":"s1","title":"Introduction","level":1,"start_page":1,"end_page":2}],
  "figures": [{"num":"1","page":4,"caption":"...","region":""}],
  "tables":  [{"num":"1","page":3,"caption":"..."}],
  "equations":[{"num":"(1)","page":2,"type":"display"}],
  "references":[{"num":1,"text":"...","page":10}],
  "scanned_pages": [], "unreadable": [], "notes": []
}
```
- 用 pdf-text-tool **按页或页区间**提取（保留页边界）；先取首页/摘要/目录页确定章节树与起始页，
  再按章节页区间取文本，避免整篇一次性灌入上下文。
- 判定：单页字符密度极低或乱码 → 记入 `scanned_pages` 并交给 ocr-tool；双栏 →
  `layout=two_column`（按栏拼接、以渲染页核对阅读顺序）；正文抽样判断语言。
- 图/表/公式/参考文献的「编号+页码」清单必须与提取一致；无编号的图记 `num:null`+页码。
- 若工具无页区间能力：退化为整篇提取+章节正则切分，此时**所有 page 字段记 null**，
  锚点只到「章节+引句」，相应 status 降为 `uncertain`。

### Step 2 逐节精读（预算大头；约 25–32 请求）
- 按 paper_map 顺序逐节读取该节页区间文本（每节 1 次读取；大节拆 2 次）。
- 每节产出 `/app/output/notes/sections/s<NN>_<slug>.md`（骨架见
  `templates/section_note.template.json`）：节目、研究问题、论点链、方法/实验条件、重要发现、
  与前后节的关系、证据（引句+锚点）。
- **优先级**：task.md 点名的章节/问题先做；其余按阅读顺序补齐；做不完的在
  `/app/output/notes/sections_index.json` 记 `skipped_reason`，不悄悄丢弃。
- **全节覆盖硬规则**：paper_map 的每个章节都必须有节笔记文件——优先章节做完整精读；
  其余至少写**存根**（title / pages / purpose / 1–2 条关键点 + 锚点，`status: partial`）。
  只有页面确实不可读的节才允许进 skipped_reason。质检第 9 项核查，缺文件即 fail。
- 每完成一节立即落盘，并更新 `sections_index.json`。

### Step 3 论文卡片（约 3–4 请求）
- 产出 `/app/output/notes/card.json`，字段固定 17 项（定义见 `docs/field_dictionary.md`）：
  `bibliographic` / `background` / `research_problem` / `objectives_and_hypotheses` /
  `datasets_and_samples` / `materials_and_equipment` / `methodology` /
  `independent_variables` / `dependent_variables` / `key_parameters` /
  `equations_and_methods` / `main_quantitative_results` / `key_findings` /
  `author_conclusions` / `premises_and_conditions` / `limitations` / `future_directions`。
- **完整性硬规则**：17 个字段必须全部给出——原文没有的写 `Not reported` + reason，
  无法判断的写 `Uncertain` + reason；空值不带标记或没有 reason 会被质检判 fail（第 11 项）。
- 每字段结构：`{"value": ..., "status": "reported|calculated|inferred|not_reported|uncertain",
  "evidence": [{"anchor": "...", "quote": "...", "status": "..."}]}`。
- `premises_and_conditions` 必须显式回答：**结论在什么前提/样本/条件下成立**（评分重点）。
- 卡片内不允许自相矛盾；矛盾值只能进 conflicts 列表（见第 2 节规则）。

### Step 4 知识点索引（约 4–6 请求）
- 产出 `/app/output/notes/knowledge_index.json`（数组），条目类型
  `concept | abbreviation | parameter | variable | equation | model | dataset |
  quantitative_finding | assumption | method`，schema 见 `docs/field_dictionary.md`。
- 术语：首见处写全称+缩写；同义合并进 `aliases`；**仅在含义可证明等同时合并**，否则分开保留；
  同一量不同值 → 两条都留并互填 `conflicts_with`，不擅自取舍。
- 参数条目必须带 `value / unit / condition / related_variable / anchor / status`。

### Step 5 条件执行：参数核验 / 图复现（仅当 task.md 要求；各约 4–8 请求）
**参数核验**：
1. 从笔记中挑出目标参数及其原文来源（数值、单位、实验条件、公式）。
2. 参照 `templates/verification_report.template.json` 与 `scripts/verify_example.py` 生成
   `/app/output/verification/verify_<topic>.py`：只用已提取数据；**缺失输入在 `missing_inputs`
   列出并给部分实现，绝不编造数据让代码跑通**。
3. 用 scientific-python 运行，stdout 与原论文报告值对比，写
   `/app/output/verification/verification_report.json`：
   `{expected, computed, match, discrepancy, possible_cause, inputs:[anchors]}`；不一致照实记录。

**图复现**：
1. 定位目标图（paper_map.figures），pdf-render-tool 渲染所在页并裁剪图区 →
   `/app/output/figures/original_figN.png`。
2. 数据来源只能是：原图数据文件（如有）、论文表/正文数值；都不可得时**不伪造、不硬凑**。
3. matplotlib 画 `/app/output/figures/repro_figN.png`，轴标签/单位/图例/条件照抄原文。
4. 判定复现级别：`exact`（原始数据）/ `numerical`（报告值）/ `approximate`（目视重建）/
   `unable`（信息不足）。写 `/app/output/figures/figure_comparison.json`
   （相似点/差异点/可能原因/级别）；**无原始数据绝不标 exact**。

### Step 5b 任务覆盖矩阵（1–2 请求）
- 产出 `/app/output/notes/requirements_table.json`（模板
  `templates/requirements_table.template.json`）：把 task.md 的**每条要求**（含问答、翻译、
  提取、核验、复现等分项）与 output_contract 的每个字段各记一条：
  `{requirement_id, requirement, answered_in(产物+字段), where(锚点或路径), status: met|partial|missing,
  note}`。
- **不允许静默漏答**：做不了的要求标 `missing` + 原因；部分完成标 `partial` + 缺口。
- 每条 `met` 的条目必须在 `answered_in`/`where` 里能定位到真实产物或锚点（质检第 12 项核查）。

### Step 6 机械质检（1–3 请求）
- 用 python 运行 `scripts/qc_validate.py --app-output /app/output --work /app/work
  --case /input/case.json --out /app/output/quality/qc_report.json`，
  **12 项**检查：契约字段与类型、锚点页码在 [1,page_count]、引句非空、数字溯源、
  图/表号存在、产物路径存在、状态自洽、冲突登记、章节覆盖、复现级别诚实、
  卡片字段完整（17 项）、任务覆盖矩阵（详见脚本 docstring）。
- 报出的问题逐条修复（重新核实原文锚点）或如实降级（status/uncertainty）；
  **不通过篡改数据「通过」检查**。
- python 完全不可用时：按 SKILL.md 第 4 节清单逐项人工核验，qc_report.json 标 `manual:true`。

### Step 7 汇总 result.json（1–2 请求）
- **语言规则（全程适用）**：笔记正文、卡片 value、result 主答案一律用 **task.md 所用语言**书写
  （无法判断时用中文）；原文引句 quote 保留原文；术语与标题双语（原文 + [译文]）。
- 以 input 的 `output_contract` 为准，**逐字段保留键名与类型**，并把契约字段平铺到 result 根级
  （评审直接读 `result[key]`）；额外字段只增不替。
- 必含：`case_id`、`status`（四选一）、任务主结果、**`main_result`（内联主答案）**、
  `artifacts`（全部指向 /app/output 真实文件）、
  `requirement_coverage`（= requirements_table.json 的内容，评审可直接核对每条要求的回答位置）、
  证据记录、`quality`（qc 摘要）、`uncertainty`（`unreported / uncertain / conflicts / gaps`
  四列表）、`limits`、`errors`。
- `main_result` 结构：`{answer_summary: "按任务语言写的主答案，每条关键论断带锚点（2–6 段）",
  by_requirement: [{requirement, answer, anchor, status}]}` —— 评审无需打开任何文件即可核对答案。
- `status="success"` 仅当：契约字段全部可答 + 质检关键项全过 + 无未处理冲突；
  否则 `partial`；关键材料不可读且无法恢复 → `unable_to_determine`；执行失败 → `failed`（注明原因）。

## 2. 核心规范（全文见 docs/）

**证据锚点**（`docs/evidence_anchor_spec.md`）：
`[文件 | p页码 | §章节 | 定位]`，定位 ∈ `para i`（第 i 段，仅在可分段时）/ `Fig. n` / `Table n` /
`Eq. (n)` / `caption` / `footnote` / `abstract` / `ref[n]`。每条证据附 ≤240 字原文引句（原文语言）。
页面与图/表/公式编号必须真实存在于提取结果；OCR 来源一律 `uncertain`，不得升级为 `reported`。

**状态五档**：`reported`（原文明确）/ `calculated`（由原文数据算出，注明公式与输入锚点）/
`inferred`（合理推断，注明依据）/ `not_reported`（原文未给）/ `uncertain`（无法可靠判断，注明原因）。

**数字与单位**（`docs/extraction_rules.md`）：数值与单位照抄、不改精度；**禁止静默换算**
（如需换算，新行标 `calculated` 并给换算系数与输入锚点）；区间保持原写法；正负号、上下标、
有效位数不变。

**冲突与缺失**：同一量多处不一致 → 保留全部出处、列入 conflicts、标 `needs_human_review`，
不取舍；材料缺失 → 字段值 `Not reported` + reason；无法判断 → `Uncertain` + reason。

**结构保真**：sections 列表 = 原文实际标题顺序（原文没有 Discussion 就不写 Discussion）；
小节、附录、补充材料照实收录并标明所在文件。

**预算守卫**：≤12 请求必须完成 Step 0–1 并保存 result 骨架；≥40 请求启动**完整性回填**
（为缺文件的章节写存根、补齐卡片空缺字段、填完覆盖矩阵）；≥45 请求停止开新节、只做收尾；
≥55 请求只允许写 result.json。900 秒到点立即按 Step 7 收尾。

## 3. 异常处理速查（细则见 `docs/failure_handling.md`）

| 情况 | 识别 | 恢复 | 结果影响 |
|---|---|---|---|
| 扫描件/无文本层 | 字符密度极低/乱码 | ocr-tool 逐页；OCR 值标 `uncertain`；关键数值渲染核对 | partial |
| 双栏错序 | 文本列交错 | 按栏拼接或渲染核对顺序；layout 记录 | 无（如实标注） |
| 缺图/表/公式 | paper_map 缺失 | 记 missing + 页码；字段写 Not reported | partial |
| 超长文档 | 页数过多或预算告急 | 按节增量 + 优先级；跳过节登记 skipped_reason | partial |
| 非英文论文 | 语言检测 | 保留原文术语与引句原文；译文标 [译文]；双语卡片 | 无 |
| 加密/不可读 PDF | 提取报错 | 记录错误；可用部分照做；写明人工接管点 | unable_to_determine |
| 数值冲突 | 同量不同值 | 全出处保留 + conflicts | partial |
| 实验数据不完整 | 核验缺输入 | missing_inputs + 部分实现，不编造 | partial |
| 不支持的格式 | 无法解析 | 尝试 office-renderer 转换；不行则 failed+原因 | failed |
| 响应超 16384 token | 工具截断 | 缩小页区间重试；已落盘内容不丢 | 无 |

## 4. 收尾自查清单（Step 6 前人工过一遍）

- [ ] 章节骨架与原文标题顺序一致，无凭空新增章节；**每个章节都有节笔记（至少存根）**
- [ ] 17 个卡片字段全部有值或显式 Not reported / Uncertain（带 reason）
- [ ] 每条关键论断带锚点+引句；页码在 [1, page_count] 内
- [ ] 卡片与索引中的数字都在引句中出现，或标 calculated/inferred 且有输入锚点
- [ ] 结论的前提条件（premises_and_conditions）已写
- [ ] task.md 每条要求都有覆盖矩阵条目（met/partial/missing），无静默漏答
- [ ] result.json 的 main_result 内联主答案已写，正文语言与 task.md 一致
- [ ] 冲突、缺失、不确定分别登记；无「把不确定写成事实」
- [ ] 核验脚本真实运行过，执行输出已存档；图复现级别诚实
- [ ] result.json 保留 output_contract 全部字段与 case_id；产物路径全部真实存在
- [ ] status 与实际完成度一致；partial 写明边界与缺口

## 5. 包内资源

- `scripts/paper_inventory.py`（输入清点+SHA-256+PDF 页统计）、`scripts/qc_validate.py`
  （12 项机械质检）、`scripts/verify_example.py`（核验代码示例，纯示意）
- `docs/field_dictionary.md`（17 卡片字段+知识条目+参数字段全定义）、
  `docs/evidence_anchor_spec.md`（锚点语法与诚实规则）、`docs/extraction_rules.md`
  （数字/单位/术语/合并/冲突规则）、`docs/failure_handling.md`（异常矩阵与恢复流程）
- `templates/`：卡片/节笔记/知识条目/参数/result/核验报告/图对比/任务覆盖矩阵 JSON 模板
- `examples/`：最小调用示例（输入、任务、示意输出，均标注为示例，非官方案例结果）
- `README.md`（安装、调用、依赖、限制、维护）、`reports/SELFTEST.md`（本地自测证据）

资源路径以本技能安装目录（通常 `/skills/weekly-skill`）为根；若运行环境路径不同，
先在文件系统里按文件名定位本目录，再用绝对路径运行脚本。
