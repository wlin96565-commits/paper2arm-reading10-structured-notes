# 双语对照报告模板（bilingual_report）

`scripts/build_result.py` 会按此结构自动生成 `/app/output/bilingual_report.md`；
本模板同时作为 Agent 手工补写时的规范。

```markdown
# 双语对照报告（bilingual report）

- case_id: `<case_id>`
- status: `success|partial|unable_to_determine|failed` | case_status: `...`
- 元数据：`<title>` | DOI: `<doi>`

## 术语表（锁定译名）

| 术语 | 缩写 | 译名 | 频次 | 置信度 |
|---|---|---|---|---|

## 段落级双语对齐

### <章节名>

**[P003-01 | p3 | body]**（未翻译时标注）

> EN: <原文>

ZH: <译文>

不确定：<列表>

## 图表

- [p2] Fig. 1 | 原文题注：<...>

## 公式

- [p3] `E = mc^2`

## 不确定与未译

- P005-02 (p5, Results)：<原文前 120 字>
- 人工确认项：<位置与说明>

> 译文证据见 result.json 的 paragraphs[].evidence。
```
