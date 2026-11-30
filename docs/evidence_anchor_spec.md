# 证据锚点规范（Evidence Anchor Specification）

目的：每条关键笔记都能回到原文的真实位置，且位置可以被独立复核。
锚点必须来自实际提取，**不编造页码、段落号、图号、表号**。

## 1. 锚点语法

```
[文件 | p页码 | §章节 | 定位]
```

- 文件：/input 下相对文件名，如 `paper.pdf`、`supplement.pdf`、`data.xlsx`；
  多文件材料写实际文件名。
- 页码 `pN`：PDF **物理页码**（1 起），必须来自按页提取结果；N 必须在
  [1, paper_map.page_count] 内。若原文印刷页码与物理页不同，可追加
  `(印刷页 xx)`，但物理页必须给。页归属不可靠时省略 pN 并标 `uncertain`。
- 章节 `§title`：锚点所在最近的原文章节标题（原语言，截断至 40 字符）。
  章节必须存在于 paper_map.sections。
- 定位 `locator`，取值之一：
  - `para i`：该章节内第 i 段（从提取文本数起，i ≥ 1 且不超过该节实际段落数；
    段落分界不清时**不写 para**，改写 quote 让读者自行定位）；
  - `Fig. n` / `Table n`：图/表编号（真实存在于 paper_map 的编号清单）；
  - `Eq. (n)`：公式编号；
  - `caption`：图表标题；`footnote`：脚注；`abstract`：摘要；`ref[n]`：参考文献第 n 条；
  - `title`：标题区（作者/单位/基金信息）。
- 无法给出 locator 时写成 `[file | pN | §title | —]`，并在该条 status 标 `uncertain`
  （这是「最精确的可靠引用」，不得为凑格式硬编段落号）。

示例：
```
[paper.pdf | p4 | §2 Methods | para 2]
[paper.pdf | p6 | §3 Results | Table 2, row 3]
[paper.pdf | p9 | §4 Discussion | —]
[supplement.pdf | p2 | §S1 | Eq. (S3)]
```

## 2. 引句（quote）规则

- 每条 `reported` / `calculated` 的证据必须附 ≤240 字符的**原文引句**（原语言），
  引句与断言的数值/表述逐字对应；
- 引句从提取文本复制，不转写、不改字；截断处用 `…`；
- 数值型断言（如「准确率 94.2%」）的引句必须包含该数值；
- `inferred` 不强制引句，但 `evidence` 里给依据句；
- OCR 文本的引句照录并标 `uncertain`，关键数字用页面渲染图复核后再决定是否引用。

## 3. 页归属规则

- 页码只在下述情况才可写：文本是按页/页区间提取且页边界明确（提取时保留页标记）；
- 整篇提取无页标记 → 所有锚点省略 pN，status 降 `uncertain`，在 paper_map.notes 说明；
- 跨页段落 → 页码写该段起始页；
- 图/表/公式 → 页码写其出现页（以提取或渲染确认的页为准）。

## 4. 段落计数规则

- `para i` 只在该节提取文本能明确切分为 ≥2 段且 i ≤ 段数时使用；
- 标题行、图题、表题不算段落；
- 列表项若无法稳定编号则不使用 para，改 quote 定位。

## 5. 证据状态

每条证据自带 `status`（与字段状态同一套五档），含义：

| status | 用在此处的含义 |
|---|---|
| `reported` | 引句与断言逐字一致，来源明确 |
| `calculated` | 断言由引句数据经公式/步骤算出 |
| `inferred` | 断言由引句合理推出 |
| `not_reported` | 原文没有该信息（仅用于字段值，不用于引句） |
| `uncertain` | 有来源但无法可靠确认（OCR/版式/表述矛盾） |

## 6. 诚实规则（红线）

1. 页码/段落号/图号/表号/公式号只能在提取与 paper_map 中真实存在时写出；
2. 无法精确定位 → 给最精确的页面+章节，status 降级，不硬凑；
3. OCR 值永远是 `uncertain`，除非页面渲染复核确认；
4. 同一个锚点不得同时被两条互相矛盾的断言引用而不登记冲突；
5. 索引/卡片里的数字必须能在其引句里找到，否则必须标 `calculated`（给输入锚点）
   或 `inferred`（给依据）——机械质检会核查此项。

## 7. 与结果文件的对应

`result.json` 的 `evidence_records` 汇总所有重要断言的锚点，供评审一键回溯；
`card.json` / `knowledge_index.json` 内的 evidence 与之一致（同锚点同引句）。
