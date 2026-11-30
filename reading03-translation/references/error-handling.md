# 异常与边界处理（error-handling）

可靠体验 10 分里「异常处理 3 分」考的就是本表。规则：**每种异常都有探测方法、处置动作、状态映射与
人工接管点**；处置后必须写进 `result.errors` / `uncertainty`，不得静默跳过。

## 1. 症状 → 探测 → 处置 → 状态 总表

| 症状 | 探测方法 | 处置动作 | result.status 影响 |
|---|---|---|---|
| 扫描件/无文字层 | extract_pdf.py 报告 `stats.text_ratio` 低、`needs_ocr_pages` 非空 | 对低文本页调用平台 ocr-tool（或脚本 OCR 回退）重提取；OCR 结果标 `method="ocr"`、confidence 按词置信度记入 `uncertainty.ocr_low_confidence`；OCR 不可用 → 该页段落 `untranslated`，原文位置留页号 | 可成功（OCR 良好）→ success；缺页文本 → partial；全文无文本且无 OCR → unable_to_determine |
| 个别页损坏/空白 | 页字符数 < 50 且渲染为空白 | pdf-render-tool 渲染该页目检；确认损坏 → 该页记 `errors`（页号+原因），后续页继续，不中断全文 | partial |
| 多栏抽取错乱（栏间串行） | 段落行序异常：单行字数忽多忽少、句意跨栏断裂 | extract_pdf.py 已按栏聚类排序；仍乱时：对异常页用 pdf-render-tool 目检 + 按栏手动重排该页 `paragraphs` 顺序（重排后重跑脚本校验 ID 连续性） | 修复成功 → 正常；无法修复 → partial + 该页 uncertainty |
| 公式被渲染为图片 | 公式行无字符（空白块）但页面有图块 | 保留公式占位（`formulas[].status="image"`），译文对应位置写「（公式见图，编号 (n)）」；不猜测公式内容 | 仍可 success（注明公式为图片）；关键公式缺失且无法读取 → partial |
| 表格为图片/无结构文本 | 表格区字符为乱序碎片 | 保留原始碎片文本为 `table_text` 段落并整段译（按可见文本）；碎片不可读 → 该表 caption 译出、内容标 `untranslated` + 页码 | partial（若表格在任务要求范围内） |
| 未识别缩写（无展开式） | 术语表 `abbrev` 存在但无 definition | 检索全文找展开式；仍无 → `zh=原文缩写`，notes「全文未给全称，保留」，列 uncertainty | 不降级 |
| 术语歧义（多义项） | 同词多个义项语境 | 按 terminology-policy §2.6 拆分义项条目，notes 写语境依据 | 不降级 |
| 参考文献不完整/无法解析 | bibliography 条目数 < 正文最大引用编号 | 如实记录「正文引用 [n] 到 n_max，解析出条目 m 条」，缺失条目列 uncertainty.material_gaps；不编造缺失条目 | 不影响全文翻译；若任务要求译文献列表 → partial |
| 上下文依赖表达（this/former）无法消歧 | 复核时无法唯一确定指代 | 保留模糊指代（「该…」）+ uncertain 说明 | 不降级 |
| /input/case.json 缺 output_contract | 读取时字段缺失 | 按本 Skill 规范 schema 兜底；errors 记录「契约缺失，按默认 schema 输出」 | 不降级 |
| 翻译模型请求失败（网络/超时） | 请求异常 | 重试 1 次 → 仍失败：该批段落 `untranslated`，继续翻译其余批次；最后用 build_result.py 打包 partial | partial |
| 预算耗尽（64 请求/900s） | 请求计数或计时到达阈值 | 立即 build_result 打包已译部分；未译段落进 untranslated；errors 记录预算耗尽点与剩余工作 | partial（诚实先交） |
| 输入文件缺失/不可读 | 打开失败 | errors 记录路径与原因；不虚构内容 | unable_to_determine（无任何材料）/ failed（系统级异常） |
| 输出目录不可写 | 写 /app/output 失败 | 尝试 /app/work/output 回退；仍失败 → errors 记录，结果留在 stdout 摘要 | failed |

## 2. 状态与诚实原则

- `unable_to_determine`：**有能力判断但材料不支持判断**（如全文扫描且无 OCR）。不是「没做完」的借口。
- `failed`：系统级失败（异常、脚本崩溃、写盘失败）。必须给出异常类型与人工接管点。
- `partial`：可交付但不完整。必须在 `uncertainty`/`errors` 写明「缺什么、缺在哪、为什么」。
- 任何状态都必须伴随**可复核的证据**；「读不出来」也要给出读不出来的证据（text_ratio、页字符数、
  OCR 置信度），而不是一句结论。

## 3. 人工接管点清单（写进 result.uncertainty.human_confirmation_items）

只要出现以下任一情况，就列入人工确认项并给出位置：
1. 关键数字/公式/结论与原文疑似不符且复核无法确定；
2. OCR 低置信词恰好是数字/术语；
3. 术语歧义影响结论语义；
4. 段落跨页断裂无法确定接续关系；
5. 参考文献缺失条目；
6. 图表内容不可读但任务要求引用其结论。
