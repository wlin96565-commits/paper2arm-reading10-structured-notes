# 字段字典（Field Dictionary）

本文件定义本技能产出的全部结构化字段。所有产物必须使用这里的字段名与取值域；
未知信息写显式标记（`Not reported` / `Uncertain`），不用空串或占位数值冒充。

## 1. 状态词汇（status vocabulary）

每个「值」都带一个 `status`，只允许以下五档：

| status | 含义 | 示例 |
|---|---|---|
| `reported` | 原文明确写出 | 摘要中原文出现 "accuracy of 94.2%" |
| `calculated` | 由原文数据经公式算出 | 由表 2 的 4 个数字求均值得 3.25（记录公式与输入锚点） |
| `inferred` | 由原文合理推断 | 方法节写「随机分组」推断为随机对照设计（注明依据） |
| `not_reported` | 原文未报告该信息 | 未给出置信区间 |
| `uncertain` | 无法可靠判断 | OCR 模糊、两处表述矛盾、版面混乱 |

规则：
- `reported` 必须带原文引句（quote）；
- `calculated` 必须带公式/步骤与输入锚点；
- `inferred` 必须写明推断依据；
- `not_reported` / `uncertain` 必须写 reason；
- OCR 得到的值一律 `uncertain`，不得升级为 `reported`。

## 2. 论文卡片字段（card.json，17 项）

每字段结构：
```json
{
  "value": "<内容>",
  "status": "reported|calculated|inferred|not_reported|uncertain",
  "evidence": [
    {"anchor": "[file | pN | §title | locator]", "quote": "<≤240字原文引句>", "status": "..."}
  ],
  "reason": "<not_reported/uncertain 时必填>"
}
```

| 字段 | 内容要求 |
|---|---|
| `bibliographic` | 标题、作者、发表信息（期刊/会议/预印本/年份/DOI/卷期页码）、语言。原文没写的项逐项标 Not reported |
| `background` | 研究背景与动机：问题为何重要、已有共识与缺口（据 Introduction 提炼，不引入外部知识） |
| `research_problem` | 论文要解决的核心问题，原文表述优先 |
| `objectives_and_hypotheses` | 研究目标与假设（H1/H2…或文字表述），逐条列出并区分「作者明说」与「从叙述归纳」 |
| `datasets_and_samples` | 数据集/样本：名称、来源、样本量、抽样/纳入排除标准、分组、时间地点、统计特征（均数/标准差等按原文） |
| `materials_and_equipment` | 实验材料与设备：型号、厂商、试剂、软件及版本、仪器参数，照抄原文表述 |
| `methodology` | 研究设计与方法：设计类型、处理/干预、测量方法、统计方法、显著性水平、随机/盲法、伦理审批等 |
| `independent_variables` | 自变量（含分组/水平）与操作定义 |
| `dependent_variables` | 因变量/结局指标与测量方式 |
| `key_parameters` | 重要参数列表，每条 `{name, value, unit, condition, related_variable, anchor, status}`；数值/单位照抄、不改精度 |
| `equations_and_methods` | 公式与计算方法：逐条记录（原编号、线性化写法、符号含义、适用范围） |
| `main_quantitative_results` | 主要定量结果：效应量、p 值、CI、性能指标、表格/图的核心数字；每条带 Table/Fig 锚点 |
| `key_findings` | 关键发现（定性+定量），每条与支持证据对应 |
| `author_conclusions` | 作者结论，按原文表述；作者解释与事实分开写 |
| `premises_and_conditions` | **结论成立的前提与边界条件**：样本范围、假设、适用人群/场景、其他必要条件；无则标 Not reported |
| `limitations` | 局限：作者自述局限 + 从方法/数据可见的局限（后者标 inferred）；缺失时标 Not reported |
| `future_directions` | 未来工作（作者提出的 + 可见缺口推断，后者标 inferred） |

> 跨论文可比较：字段名固定，不随论文结构变化；论文本身没有的字段值写
> `Not reported`，不删除字段、不换成别的名称。
> **完整性硬规则**：17 个字段必须全部给出；空值必须标 `not_reported`/`uncertain` 且带
> reason，否则机械质检（第 11 项）判 fail。

## 2b. 任务覆盖矩阵（requirements_table.json / result.requirement_coverage）

task.md 的每条要求与 output_contract 的每个字段各记一条，杜绝静默漏答：

```json
{"requirement_id": "r1", "requirement": "…", "answered_in": "card.json/main_quantitative_results",
 "where": "[paper.pdf | p6 | §Results | Table 2]", "status": "met|partial|missing",
 "note": "partial/missing 时必填：缺口或原因"}
```

- `met`：必须在 `answered_in`/`where` 定位到真实产物或锚点；
- `partial`：note 写明已做与缺口；`missing`：note 写明为何未做；
- result.json 的 `requirement_coverage` 直接引用本表内容，评审可逐条核对（质检第 12 项）。

## 3. 章节笔记字段（sections/sNN_slug.md，JSON 块）

```json
{
  "section_id": "s1",
  "title": "<原文标题>",
  "level": 1,
  "pages": [1, 2],
  "purpose": "本节作用",
  "research_questions": ["..."],
  "arguments": [{"claim": "...", "support": ["evidence…"]}],
  "methods_and_conditions": ["..."],
  "findings": ["..."],
  "relations": {"follows": "s0", "leads_to": ["s2"], "note": "本节承上启下说明"},
  "evidence": [{"anchor": "...", "quote": "...", "status": "..."}],
  "status": "complete|partial|skipped",
  "notes": ""
}
```

- `title` 用原文标题（原语言）；中文环境可加 [译文] 但保留原文。
- 章节顺序与原文标题顺序一致；原文没有的章节不虚构。

## 4. 知识点索引条目（knowledge_index.json，数组）

```json
{
  "id": "k001",
  "type": "concept|abbreviation|parameter|variable|equation|model|dataset|quantitative_finding|assumption|method",
  "term": "<规范术语>",
  "aliases": ["同义表述…"],
  "definition": "<定义或数值表述>",
  "unit": "<单位，原文写法>",
  "condition": "<实验/适用条件>",
  "related": ["k002"],
  "conflicts_with": ["k007"],
  "evidence": [{"anchor": "...", "quote": "...", "status": "..."}],
  "status": "reported|calculated|inferred|not_reported|uncertain"
}
```

- `abbreviation` 条目：term=缩写，definition=全称+首见位置。
- 合并规则：**仅在含义可证明等同时合并**（引句可互相印证），等价表述进 `aliases`；
  相近但不等价的概念分开保留。不得为省事合并。
- 矛盾规则：同一量不同值 → 两条都保留并互填 `conflicts_with`，同时在 card 的
  `main_quantitative_results` 里登记冲突。
- 术语一致性：全包内同一概念用同一 `term`，别名只出现在 `aliases`。

## 5. 参数条目（key_parameters / knowledge_index 中的 parameter）

| 字段 | 要求 |
|---|---|
| `name` | 参数名（原文术语） |
| `value` | 数值，照抄原文写法（含范围、±、置信区间） |
| `unit` | 单位，原文写法；无单位标 `dimensionless`（若原文如此） |
| `condition` | 实验条件（温度/压力/组别/模型/时间点等） |
| `related_variable` | 关联变量名 |
| `anchor` | 证据锚点（含页码） |
| `status` | 五档之一 |

禁止：静默单位换算、四舍五入、精度改写、把表格内插值写成原文值。

## 6. 核验报告字段（verification_report.json）

```json
{
  "topic": "…",
  "script": "verify_<topic>.py",
  "expected": [{"param": "…", "value": "…", "anchor": "…"}],
  "computed": [{"param": "…", "value": "…", "how": "公式/步骤"}],
  "match": "yes|no|partial",
  "discrepancy": "…",
  "possible_cause": "…",
  "inputs": [{"anchor": "…", "quote": "…"}],
  "missing_inputs": ["…"],
  "run": {"command": "…", "exit_code": 0, "stdout_file": "…", "status": "ok|failed|not_run"}
}
```

## 7. 图对比字段（figure_comparison.json）

```json
{
  "target_figure": "Fig. 3",
  "level": "exact|numerical|approximate|unable",
  "data_source": {"kind": "raw_data_file|paper_table|paper_text|visual_estimate|none", "path": "…", "anchor": "…"},
  "reproduced": "figures/repro_fig3.png",
  "original_crop": "figures/original_fig3.png",
  "comparison_image": "figures/compare_fig3.png",
  "similarities": ["…"],
  "differences": ["…"],
  "possible_causes": ["…"],
  "reason_when_unable": "…"
}
```

`level` 判定：`exact` 仅当有原始数据文件并据此绘制；`numerical` 用论文报告值；
`approximate` 目视重建；`unable` 信息不足（必须给 reason）。绝不虚报 `exact`。

## 8. result.json 兜底 schema（output_contract 为准）

`output_contract` 声明的字段必须逐字段保留键名与类型并平铺到根级；额外字段只增不替。
未声明契约时使用以下兜底结构：

```json
{
  "case_id": "string",
  "status": "success|partial|unable_to_determine|failed",
  "task_summary": {"task_type": "…", "requirements": ["…"], "coverage": "…"},
  "main_result": {"answer_summary": "…", "by_requirement": [{"requirement": "…", "answer": "…", "anchor": "…", "status": "met"}]},
  "artifacts": {"card": "…", "sections_index": "…", "knowledge_index": "…",
                "verification_report": "…", "figure_comparison": "…"},
  "evidence_records": [{"claim": "…", "anchor": "…", "quote": "…", "status": "…"}],
  "requirement_coverage": [{"requirement_id": "…", "requirement": "…", "answered_in": "…", "where": "…", "status": "met", "note": ""}],
  "quality": {"qc_report": "…", "passed": 0, "total": 12},
  "uncertainty": {"unreported": ["…"], "uncertain": ["…"], "conflicts": ["…"], "gaps": ["…"]},
  "limits": "…",
  "errors": []
}
```

- `main_result`：内联主答案。`answer_summary` 用 **task.md 的语言**写 2–6 段，
  每条关键论断带锚点；`by_requirement` 逐条要求给答案+锚点+met/partial/missing。
  评审无需打开其他文件即可核对（status=success 时质检第 7 项强制要求非空）。
- 语言规则：笔记正文、卡片 value、主答案用 task.md 语言（无法判断时用中文）；
  quote 保留原文；术语与标题双语。
- `artifacts` / 路径字段：全部指向 /app/output 下**真实存在**的文件。
- `status="success"` 仅当契约字段全部可答 + 质检关键项通过 + 无未处理冲突；
  其他如实 `partial` / `unable_to_determine` / `failed` 并写明原因。
