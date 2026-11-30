# 校验与修正报告模板（correction_report）

`scripts/build_result.py` 会按此结构自动生成 `/app/output/correction_report.md`。

```markdown
# 校验与修正报告（correction report）

- case_id: `<case_id>`
- 机械校验汇总：pass=<n> warn=<n> fail=<n>（critical=<n> major=<n> minor=<n>）

## 检查项结果

| 检查 | 结果 | 说明 |
|---|---|---|
| V1_para_completeness | pass | src=11 tr=11 missing=0 extra=0 order_ok=True |
| V2_numbers | pass | 数字缺失=0 数字多出=0 |
| ... | | |

## 修正条目

| 原文位置 | 问题 | 严重级 | 原文 | 原译 | 拟改 | 校验状态 |
|---|---|---|---|---|---|---|
| P003-02 | number_missing | critical | 0.05 mg/L | 0.5 mg/L | 0.05 mg/L | applied |

## 契约完成度

- case_id: filled
- paragraphs: filled
- ...

> pending 的修正条目未解决时，result.status 不得为 success。
```

修正条目状态只有三种：`applied`（已改并复检通过）/ `pending`（已提未改）/
`rejected`（复核确认无需改，须写理由）。每次修正后必须重跑
`verify_translation.py`，以复检结果更新状态。
