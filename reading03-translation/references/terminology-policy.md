# 术语提取与一致性策略（terminology-policy）

术语一致性是本题第一得分点。策略：**脚本自动提取候选 → Agent 一次性定稿 → 全篇锁定执行 → 校验回查**。

## 1. 提取来源与优先级（scripts/extract_terms.py）

| 来源 | 示例 | 优先级 |
|---|---|---|
| 标题/摘要/章节标题中的实词 | "attention mechanism" | 最高 |
| 缩写及展开式 `Full Name (ABBR)` / `ABBR (Full Name)` | DNN (deep neural network) | 高 |
| 高频名词短语（≥2 次） | "gene expression" | 高 |
| 学科后缀词（见 §4 表，频次 ≥3） | "polymerase" | 中 |
| 内置种子词表命中（≥1 次即收） | "accuracy" | 中 |
| 其余候选 | — | 低（默认不入表，除非 Agent 认为必要） |

- 每条术语记录：`term, type, abbrev, zh, definition, domain, frequency, sources[], in_title, confidence, variants[], notes`。
- `sources[]` 是术语出现的段落 ID 列表——这是**一致性校验的依据**。

## 2. 定稿原则（Agent 填 zh 时执行）

1. **学科惯例优先**：有通行译名（教材/国标/领域综述一致使用）→ 用通行译名。
2. **一致性优先于个人偏好**：一个术语全文只允许一个 `zh`；出现「术语 X 在 A 段译 A、B 段译 B」即
   `term_inconsistent`，必须回填修正。
3. **缩写保留**：首次出现写「中文全称（英文全称, 缩写）」，其后只用缩写；全称本身也是术语条目，
   `abbrev` 字段关联。
4. **无通行译名的新术语**：音译/直译 + 原文保留，如「transformer（原文）」，confidence=low，
   notes 说明依据（例如「社区通用直译」）。
5. **不译词**：软件/数据库/商标/物种学名/基因名/菌株号 → `zh=原文`，notes 标注「保留原文」。
6. **歧义术语**：上下文相关（如 cell 细胞/单元、culture 培养/文化）→ 以本文语境定稿并在 notes 写
   依据（如「本文为细胞培养语境，统一译『培养』」）；跨段出现不同义项时**按义项拆分两条术语**，
   notes 互链，避免一刀切错译。
7. 定稿后运行 `scripts/extract_terms.py --check` 回写 `stats.filled/unfilled`，未填项显式列出——
   不允许「术语表存在但 zh 为空」进入翻译阶段。

## 3. 一致性执行与回查（全篇锁定）

- 翻译阶段把锁定术语表放进每个批次提示词；提示词明确「术语表 zh 为唯一合法译名，不得另译」。
- 校验（verify_translation.py）对每条术语执行：其 `sources[]` 各段译文中是否出现锁定 `zh`
  （或显式 `uncertain` 标注）。缺失 → `term_missing_in_translation`（fail）。
- 存在性校验为**包含匹配**：单字译名（力/酶/熵等）可能因出现在复合词（能力、电力）中而误放行，
  此类术语以 Step 5 语义复核兜底；多字译名误放行概率很低。
- 反向扫描：译文里出现疑似新译名的候选（与锁定 zh 不同的中文科技词）→ 列入
  `verification.issues` 供修正轮统一处理。

## 4. 常用学科后缀/词缀对照（提取与定稿参考）

| 领域 | 词缀 | 建议译法 | 例 |
|---|---|---|---|
| 生物/医学 | -ase | …酶 | polymerase 聚合酶 |
| 生物/医学 | -in/-ine | …素/蛋白 | insulin 胰岛素 |
| 生物 | -ome/-omics | …组/…组学 | genome 基因组, proteomics 蛋白质组学 |
| 生物 | -osis | …病/…症 | fibrosis 纤维化 |
| 生物 | -genesis | …发生/生成 | angiogenesis 血管生成 |
| 化学 | -ane/-ene/-yne | …烷/烯/炔 | methane 甲烷 |
| 化学 | -ol | …醇 | ethanol 乙醇 |
| 化学 | -aldehyde | …醛 | formaldehyde 甲醛 |
| 化学 | -one | …酮 | acetone 丙酮 |
| 化学 | -ic acid | …酸 | acetic acid 乙酸 |
| 化学 | -ide | 化… | oxide 氧化物 |
| 物理/工程 | -ivity | …率/性 | conductivity 电导率 |
| 数学/ML | -ization | …化 | regularization 正则化 |
| ML | -er（模型类） | …器/模型 | classifier 分类器 |
| 通用 | -ability | 可…性 | scalability 可扩展性 |

## 5. 术语冲突与复核

- 同一英文术语在不同来源出现不同 `zh` → `term_inconsistent`（critical），修正轮按「学科惯例 >
  标题用法 > 频率最高用法」裁决，并在 change_log 记录裁决依据。
- 术语表可持续维护：一次翻译定稿的 `glossary.json` 可复用于同学科新文献（README「复用」节）。
- 术语不在表中但译文需要 → 允许先按惯例翻译并记入 `notes`，**但同段/全文出现第二次时必须补入术语表**
  （就地锁定，避免「表外新术语漂移」）。
