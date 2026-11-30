# 译后校验与修正准则（verification-guidelines）

校验分两层：**机械校验**（scripts/verify_translation.py，零模型成本、可复现）与 **语义复核**
（Agent 对 flagged 段落集中复核，1–2 次请求）。修正轮之后必须重跑机械校验，闭环才算完成。

## 1. 机械校验项（每项输出 pass/warn/fail + 证据）

| # | 检查项 | 判定 | 严重级 |
|---|---|---|---|
| V1 | 段落完整性与顺序：ID 与 parsed 一一对应、无缺/重/乱序 | 缺/重 → fail | critical |
| V2 | 数字保留：源段每个规范化数字在译文中出现（集合+计数） | 缺 → fail；多 → warn | critical |
| V3 | 单位保留：数字相邻单位符号集合一致 | 缺 → fail | critical |
| V4 | 公式保留：源段每个数学片段（LaTeX/符号串）逐字出现在译文 | 缺 → fail | critical |
| V5 | 引用标记保留：`[n]`、`[a,b]`、`(Author, year)` 原样 | 缺 → fail | critical |
| V6 | 图/表引用保留：Fig./Figure/Table + 编号 | 缺 → fail | major |
| V7 | 术语一致性：锁定 zh 在 sources 各段译文出现（或显式 uncertain） | 缺 → fail | major |
| V8 | 否定/限定/因果/让步提示词：源段含 → 译段应含对应中文提示（软校验） | 缺 → warn | minor |
| V9 | 长度异常：正文段落译文/原文字符比越界（目标为中文 0.25–2.5，目标为英文 0.4–3.5；中文天然约为英文 1/3 长度） | 触发 → warn | minor |
| V10 | uncertain 标记收集：译文中的「待核/原文」标记全部入 uncertain 列表 | 计数 → 记录 | — |
| V11 | 句级对齐：sentences[] 缺失或句对数与源句数偏差过大（疑似漏句/并句） | 触发 → warn | minor |
| V12 | 译法依据：正文段落未提供 notes[]（每段至少一条：术语执行/公式数字保留/代词消歧依据） | 触发 → warn | minor |

- 每个 issue 记录：`location`（段落 ID）、`type`、`severity`、`source_excerpt`、`translation_excerpt`、
  `detail`、`proposed`（拟改法）。
- 数字规范化的规则（common.py）：去千分位逗号、全角数字→半角、µ/μ 统一、`×10^±n`/`e±n`/Unicode
  上标统一为同一科学计数法形式，再比较集合。**只比较规范化后的值，不惩罚格式差异。**

## 2. 语义复核（Agent，仅对 flagged 段）

- 触发条件：V1–V7 任一 fail 的段落，或 V8/V9 warn 的段落。
- 复核内容：术语执行情况、代词指代、否定/因果是否颠倒、长句切分是否丢义、有无增译/漏译。
- 复核输出必须落回 `translations.json`（改 zh / 加 notes / 加 uncertain），**不得只口头评价**。
- 修正后重跑 `verify_translation.py`，直到无 critical/major 或达到修正轮上限（2 轮）。

## 3. 修正报告（correction report）

每个修正条目四要素，来自 `verification.issues` + 修正动作：

```markdown
| 原文位置 | 问题 | 严重级 | 原文 | 原译 | 拟改 | 校验状态 |
|---|---|---|---|---|---|---|
| P003-02 | number_missing | critical | 0.05 mg/L | 0.5 mg/L | 0.05 mg/L | applied→pass |
```

`verification.corrections[].status` 只用：`applied`（已改并复检通过）/ `pending`（已提未改）/
`rejected`（复核后确认无需改，须写理由）。**pending 存在时 result.status 不得为 success。**

## 4. 状态判定（validation-driven）

- `verification.status`：无 fail 且无 warn → `pass`；有 warn 无 fail → `partial`；有 fail → `fail`。
- result.status 判定见 output-contract §3.2：由「提取状态 + 契约完成度 + verification 结果」共同决定，
  生成骨架时一律从 `partial`/`incomplete` 起步，全部通过后才允许写 `success`/`complete`。
  **机械校验必须已执行**：verification.status=not_run 时最高只能给 partial；
  minor 提示（软校验 warn）不阻塞 success，但必须记录在 corrections 与报告中。
- 时间/请求预算耗尽时的**先交策略**：立即用 `build_result.py` 把已译部分打包成 `partial` 结果写
  `/app/output/result.json`，未译段落进 `uncertainty.untranslated` 并在 errors 注明预算耗尽点。

## 5. 复核清单（Agent 自查用，逐项打勾并写进 result.execution）

1. ✅ 契约字段是否逐项有值（contract_completion 无空）？
2. ✅ case_id 与 /input/case.json 一致？
3. ✅ 每段有 evidence.page + 逐字 quote？
4. ✅ 每个关键数字能在该段原文逐字找到？
5. ✅ 图/表题注齐全且编号与原文一致？
6. ✅ 公式原样保留？
7. ✅ 参考文献编号与正文引用一致？
8. ✅ 否定/因果/让步无颠倒、无丢失？
9. ✅ 未译/不确定/OCR 低置信项全部显式列出？
10. ✅ status 与上述事实一致（不虚报）？
