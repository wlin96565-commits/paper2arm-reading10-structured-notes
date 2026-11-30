# 异常处理与恢复（Failure Handling）

## 1. 异常矩阵

| 情况 | 识别信号 | 恢复方法 | 结果影响 |
|---|---|---|---|
| 扫描件/无文本层 | 单页字符密度极低、提取为乱码/空 | ocr-tool 逐页 OCR；OCR 值一律标 `uncertain`；关键数值用 pdf-render-tool 渲染页面人工复核；记录 `text_quality: ocr` | partial |
| OCR 部分失败 | 个别页无结果 | 失败页记入 `scanned_pages` 与 `unreadable`，标 Not reported；其余页继续 | partial |
| 双栏错序 | 提取文本左右列交错、句子断裂 | 按栏拼接（左栏后右栏）或以渲染页核对正确顺序；`layout: two_column`；用渲染图核实图表位置 | 无（如实标注） |
| 缺图/缺表/缺公式 | paper_map 编号不连续、正文引用无对应 | 记 `missing` + 出现页；对应字段写 Not reported；不补造 | partial |
| 超长文档 | 页数多或预算告急 | 按节增量处理；优先 task.md 点名内容；跳过的节在 sections_index 记 skipped_reason；预算守卫见 §4 | partial |
| 非英文论文 | 语言检测为 en/other | 保留原文术语与引句原文；译文标 [译文]；卡片关键字段双语；不逐字全译（除非 task 要求翻译） | 无 |
| 加密/权限受限 PDF | 提取报错、无内容 | 记录具体错误；能用部分（如可渲染）尽量提取；写明人工接管点；status 按可恢复程度定 partial / unable_to_determine | unable_to_determine |
| 数值冲突 | 同量多处不同值 | 提取规则 §5：全保留 + conflicts_with + uncertainty.conflicts + needs_human_review | partial |
| 实验数据不完整 | 核验缺关键输入 | missing_inputs 列出缺口 + 部分实现；绝不编造数据让脚本跑通 | partial |
| 不支持的格式 | 无法解析（如 .doc/.docx 无转换器） | 尝试 office-renderer 转换；不行 → failed + 原因 + 人工接管点 | failed |
| 响应超 16384 token | 工具输出截断 | 缩小页区间重试；已落盘内容保留；分次处理 | 无 |
| 运行环境缺包 | import 失败 | 脚本降级路径（stdlib 兜底）；记录环境缺项，不谎称已运行 | partial（qc 标 manual） |

## 2. 通用处置顺序（对每种异常）

1. **识别**：记录症状与影响范围（哪些页/哪些字段受影响）；
2. **影响**：在 paper_map.notes 与 result.json 的 limits/errors 写清影响；
3. **恢复**：按上表尝试恢复；
4. **保留**：已成功提取的内容不受影响，继续落盘；
5. **降级**：受影响产物标 partial/uncertain，不标 success；
6. **接管点**：写明需要人工介入的具体位置（文件+页码+问题）。

## 3. 断点续跑与落盘协议

- 每步产物独立成文件：`inventory.json`、`paper_map.json`、`sections/sNN_*.md`、
  `sections_index.json`、`card.json`、`knowledge_index.json`、`verification/`、
  `figures/`、`quality/qc_report.json`、`result.json`；
- 每完成一节/一步立即写盘；result.json 每步之后更新一次；
- 中断后：读 /app/work 与 /app/output 已有文件，从第一个缺失/不完整的步骤继续；
- 不再重新生成已完成且校验过的产物（除非发现错误，改动记入 `errors`）。

## 4. 预算守卫（64 请求 / 900 秒）

| 时点 | 动作 |
|---|---|
| 开局 | Step 0 先写 result.json 骨架（status=partial），保证随时可交 |
| ≤12 请求 | 必须完成 Step 0–1（契约 + 结构地图） |
| 30 请求 | 至少完成优先章节笔记 + 卡片初稿并落盘 |
| ≥40 请求 | 启动完整性回填：缺文件的章节写存根、补齐卡片空缺字段、填完覆盖矩阵 |
| ≥45 请求 | 停止开新节；只补齐卡片/索引/质检/result.json |
| ≥55 请求 | 只允许写 result.json |
| 剩 120 秒 | 立即按 Step 7 收尾：写 status/limits/gaps，保存全部已有产物 |

任何时点超时/超限，把「已完成什么、缺什么」如实写进 result.json，绝不谎报完成。

## 5. 人工接管点（needs_human_review）

以下情况必须登记 `needs_human_review` 并写明位置：
- 数值冲突且任务需要取其一；
- OCR 关键数值无法复核；
- 结论成立的前提无法从原文确定；
- 图复现缺数据但任务强制要求精确复现；
- 加密/损坏材料。

## 6. 质检失败处理

qc_validate.py 报出的每项 fail：
1. 逐项处理：能修复的（补锚点、补引句、修路径）→ 修复后重跑；
2. 不能修复的（原文确实缺失）→ 在产物中显式标 Not reported / uncertain，
   并在 qc_report 里把该项改为 `acknowledged`（注明原因），**不删除检查项**；
3. 修复动作记入 result.json 的 `errors` 或变更说明，保证可复核。
