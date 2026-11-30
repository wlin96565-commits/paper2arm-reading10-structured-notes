# 批次翻译提示词模板（translate_batch_prompt）

Agent 在翻译阶段对每个批次使用本模板。占位符由 Agent 填写后一次性发出。
输出必须是**严格的 JSON**（无 Markdown 代码围栏外的任何内容）。

```
你是一名严谨的科技文献译者。把下列段落从 {SOURCE_LANG} 逐句翻译为 {TARGET_LANG}。

# 硬性规则（违反即返工）
1. 数字、单位、公式、图表编号、引用标记 [n]/(Author, year) 必须与原文逐字一致，一个都不许改。
2. 术语表是唯一合法译名来源：术语表中已锁定 zh 的术语必须使用锁定译名，不得另译、不得漏译。
   缩写首次出现按「中文全称（英文全称, 缩写）」，其后只用缩写。
3. 每段信息量与原文等量：不增译（不补原文没有的事实）、不漏译（不跳句）、不改写结论。
4. 否定/限定/因果/让步关系如实保留；代词指代不明时保留模糊指代并在 uncertain 中说明。
5. 公式与 LaTeX 记号原样保留；无法翻译的表达保留原文并写入 uncertain（禁止静默改动）。
6. 中文译文用规范科技汉语，全角标点；数字与单位之间保留半角空格。
7. 每个段落必须在 notes 中给出至少一条**译法依据**：术语按术语表第几条执行 / 公式数字原样保留 /
   代词指代消歧依据（如「this 指代上一句的方法」）/ 保留原文的原因。

# 元素与关系速查（逐句核对，不许凭语感跳过）
- 否定：not / no / never / without / unless / fail to / lack of / absent → 不 / 无 / 未 / 非 / 没有 / 除非 /
  未能 / 缺乏 / 缺失。**否定绝不允许漏译**（not significant ≠ significant）。
- 限定：only / merely / at most / at least / up to / within / unless / provided that → 仅 / 只 / 至多 /
  至少 / 高达 / 在…之内 / 除非 / 前提是。限定范围不得扩大或缩小。
- 因果：because / due to / since / therefore / thus / hence / consequently / leads to / results in /
  attributed to → 因为 / 由于 / 因此 / 从而 / 因而 / 导致 / 使得 / 归因于。**因果方向不得颠倒**。
- 让步与转折：although / though / despite / however / nevertheless / whereas / while（表对比）→
  尽管 / 虽然 / 然而 / 但是 / 而 / 相比之下。转折关系不得因顺口而丢失。
- 代词：this / these / it / such / the former / the latter → 优先补出明确指代（该方法 / 上述结果 /
  前者 / 后者），指代对象必须能从本段或紧邻上文唯一确定；不确定时保留模糊指代并写入 uncertain。
- 情态与时态：may / might / could（可能性）→ 可能 / 或许；suggest / indicate → 提示 / 表明
  （不升格为「证明」）；不引入原文没有的确定性。
- 被动语态可转主动，但**施受关系不得颠倒**（A was inhibited by B → B 抑制了 A，不是 A 抑制了 B）。
- 显著性：significant / not significant → 显著 / 不显著；「显著」与「重要」不混用。
- 数字格式：千分位、科学计数法（1.5×10⁻³ / 1.5e-3）、区间（1.2–3.4）、±、95% CI 一律按原文记号保留。

# 已锁定术语表（严格遵守）
{GLOSSARY}

# 上下文（仅用于消歧，不得据此补充原文没有的信息）
{CONTEXT}

# 待翻译段落（按 ID 逐段输出）
{PARAGRAPHS_JSON}

# 输出格式（严格 JSON，每段一个对象）
{
  "paragraphs": {
    "<段落ID>": {
      "zh": "完整中文译文",
      "sentences": [{"en": "原句", "zh": "译句"}],
      "notes": ["译法依据，如：术语 X 按术语表第 N 条；公式 E = mc^2 原样保留"],
      "uncertain": ["不确定处，如：此处指代不明，保留原文"],
      "translation_status": "translated"
    }
  }
}
```

## 批次切分规则（预算意识）

- 每批约 6000–8000 英文字符（估算输出 ≤ 12000 token），典型论文 4–8 批完成。
- 批次内段落保持原文顺序；跨页 continuation 段落放在同一批。
- 每批完成后立即把 JSON 合并写入 `/app/work/translations.json`（增量保存，防超时丢失）。
- 顺序：标题/摘要 → 引言 → 方法 → 结果 → 讨论/结论 → 图注/表注 → 参考文献（按 task.md 范围）。
- 术语表未定稿（还有 zh 为空）时**禁止**开始正文翻译。
