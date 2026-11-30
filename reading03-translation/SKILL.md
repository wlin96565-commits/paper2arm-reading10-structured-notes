---
name: scientific-literature-translation
description: >-
  科学文献翻译技能：把英文（或中文）科研论文 PDF/文本翻译为目标语言，产出术语一致、
  段落完整、可逐段回溯原文的双语对照结果与校验报告。核心能力：术语表提取与全篇锁定
  （标题/摘要/正文/图注/结论同一译名）、结构感知分段与稳定段落 ID、段落级双语对齐、
  数字/单位/公式/引用标记的机械校验、译后修正闭环、诚实的状态与不确定性标注。
  触发词："文献翻译"、"论文翻译"、"科技文献翻译"、"英译中/中译英"、"翻译 PDF"、
  "翻译这篇论文"、"双语对照/双语对齐"、"术语表"、"译后校验/翻译质检"、
  "translate paper/pdf"、"scientific translation"、"bilingual alignment"。
  适用于需要把真实科研文献翻译为可核验双语结果的任务（含扫描件 OCR、多栏排版、
  公式图表与参考文献处理）；不适用于文学/口语文本。
---

# 科学文献翻译（scientific-literature-translation）

把「真实论文 → 结构抽取 → 术语锁定 → 分批翻译 → 机械校验 → 修正闭环 → 可核验双语交付」
做成一条可重复、可独立验证的流水线。四个目标：**术语稳、段落全、关系准、可核验**。

## 0. 运行契约（先读，再动手）

- **第一步逐条读 `/input/case.json`**：`case_id`、任务要求、`output_contract`（它的每个字段
  都必须出现在 result.json 根层并有值，见 references/output-contract.md §3.1）。再读 `task.md`：
  翻译范围（全文/指定章节）、源/目标语言、质量要求。**禁止只凭文件名或领域标签脑补论文内容。**
- 路径：输入 `/input/`；中间产物 `/app/work/`；最终交付 `/app/output/`（`result.json` +
  `bilingual_report.md` + `correction_report.md`）。路径不存在时回退 `$PWD/input|work|output`。
- 本 Skill 目录记为 `$SKILL_DIR`（含本文件 SKILL.md 的目录，通常为 `/skills/weekly-skill`；
  可用 `SKILL_DIR` 环境变量覆盖）。脚本都在这下面：`scripts/`。
- 可用工具（运行时预置）：scientific-python、pdf-text-tool、pdf-render-tool、ocr-tool、
  latex-compiler、office-renderer、browser-automation、font-discovery、official-deepseek-harness。
  本 Skill 只用 python3 脚本（纯标准库，无 pip 依赖）+ 平台 PDF/OCR 工具做兜底。
- 预算：**64 次模型请求 / 900 秒 / 每次响应 16384 token**。脚本执行不占模型请求；
  所有模型调用按第 6 节预算表执行；每完成一步立即落盘，超时也能交 partial。
- 状态枚举只用四种：`success` / `partial` / `unable_to_determine` / `failed`；
  **状态由校验结果决定，不由乐观决定**（判定表见 references/output-contract.md §3.2）。

## 1. 总原则

1. 事实优先：数字、单位、公式、图表编号、引用编号与关键论断必须可逐条回溯原文（页码+逐字引用）。
2. 不改语义：任何可能改变科学含义的取舍保留原文并写入 `uncertain`，绝不静默修改、绝不补造。
3. 术语锁定：先定稿术语表再翻译正文；一个术语全篇一个译名，标题/摘要/正文/图注/结论一致。
4. 证据可复核：每段译文带 `evidence = {page, quote}`；机械校验的每项结果与证据落盘。
5. 诚实标注：未译、不确定、OCR 低置信、材料缺口、预算耗尽分别说明，不把推测当事实。

## 2. Workflow（7 步，脚本命令可直接执行）

### Step 0 读取输入与契约（0 次模型请求）
1. 解析 `/input/case.json` → 记录 `case_id`、`output_contract` 字段清单、任务描述。
2. 解析 `task.md` → 翻译范围、源/目标语言（默认 en→zh-CN）、特殊要求。
3. 列出 `/input/` 下材料文件（论文 PDF 等），记录文件名与大小（sha256 由 build_result 自动补）。
4. 契约缺 `output_contract` 时按本 Skill 规范 schema 兜底并在 errors 记录。

### Step 1 结构抽取（0 次模型请求；脚本 4 层回退）
```bash
python3 "$SKILL_DIR/scripts/extract_pdf.py" /input/<论文> -o /app/work/parsed.json
```
- 抽取层自动回退：PyMuPDF → pdfminer → pdftotext → 内置 zlib 流扫描；纯文本输入(.txt/.md)直接解析。
- 产出（schema 见 references/output-contract.md §2.1）：稳定段落 ID `P{page:03d}-{seq:02d}`、
  章节树、图/表题注、公式、参考文献、跨页 continuation 链接、每页文本质量统计。
- 若 `parsed.json` 的 `stats.needs_ocr_pages` 非空：用平台 **ocr-tool** 对无文字层页面 OCR，
  文本按 `page_NN.txt` 存到 `/app/work/ocr/`，再合并：
  ```bash
  python3 "$SKILL_DIR/scripts/extract_pdf.py" /input/<论文> -o /app/work/parsed.json --ocr-dir /app/work/ocr
  ```
- 用 **pdf-render-tool** 目检异常页（多栏错乱、公式为图片、表格碎片），把发现写入后续处理的 notes。
- 若全文无文本且 OCR 不可用 → 直接按 `unable_to_determine` 打包（见 Step 6），不假装能译。

### Step 2 术语表定稿与锁定（1 次模型请求）
```bash
python3 "$SKILL_DIR/scripts/extract_terms.py" /app/work/parsed.json -o /app/work/glossary.json
```
- 脚本产出候选：缩写展开式、高频名词短语、学科后缀词、内置种子词表（~150 条常用科技词）。
- 用 1 次模型请求为所有 `zh` 为空的条目定稿（定稿原则：references/terminology-policy.md §2；
  歧义术语按义项拆分并写 notes 依据；无通行译名 → 音译/直译+原文保留）。
- 定稿后写回 `/app/work/glossary.json` 并**锁定**；未定稿前禁止开始正文翻译。
- 术语表驱动：后续每个翻译批次提示词必须携带完整锁定术语表（见 templates/translate_batch_prompt.md）。

### Step 3 分批翻译（≤ 20 次模型请求；增量落盘）
- 按 templates/translate_batch_prompt.md 的提示词模板逐批翻译：每批约 6000–8000 英文字符
  （估算输出 ≤ 12000 token）；段落按原文顺序切批，跨页 `continuation_of` 段同批。
- 顺序：标题/摘要 → 引言 → 方法 → 结果 → 讨论/结论 → 图注/表注 → 参考文献（以 task.md 范围为准）。
- 每批模型输出严格 JSON，**立即合并进 `/app/work/translations.json`**（schema 见
  references/output-contract.md §2.3；`zh`、`sentences[]`、`notes[]`、`uncertain[]`、
  `translation_status`）。**每段 notes 至少一条译法依据**（术语执行/公式与数字保留/代词消歧/
  保留原文的原因）。任何一批失败：重试 1 次，仍失败则该批 `translation_status="untranslated"`
  并继续后面的批次，最后如实报 partial。
- 译不准处用 `uncertain` 记录并保留原文，禁止静默改写；数字/单位/公式/引用标记原样保留。

### Step 4 机械校验（0 次模型请求；12 项检查）
```bash
python3 "$SKILL_DIR/scripts/verify_translation.py" \
  /app/work/parsed.json /app/work/glossary.json /app/work/translations.json \
  -o /app/work/verification.json
```
- 检查项与判定：V1 段落完整性/顺序、V2 数字、V3 单位、V4 公式、V5 引用标记、V6 图/表编号、
  V7 术语一致性、V8 否定/因果/让步提示词（软校验）、V9 长度异常、V10 uncertain 收集、
  V11 句级对齐（软校验）、V12 译法依据（软校验）。
- 每个问题带 `location/type/severity/source_excerpt/translation_excerpt/proposed`（可执行证据）。

### Step 5 语义复核与修正（≤ 4 次模型请求；闭环）
1. 对 flagged 段落（V1–V7 fail 或 V8/V9 warn）用 1 次模型请求集中复核：术语执行、代词指代、
   否定/因果是否颠倒、增译漏译。复核结论必须落回 translations.json（改 `zh`/加 `notes`/`uncertain`）。
2. 修正后**重跑 Step 4**；仍有 critical/major → 再修 1 轮（共 ≤ 2 轮）。
3. 修正记录写入 `/app/work/fixlog.json`：`{段落ID: "applied"|"rejected"}`（rejected 必须写理由）。
4. 2 轮后仍 pending 的 critical 问题 → 进 uncertainty.human_confirmation_items，status 降 partial。

### Step 6 组装与交付（0 次模型请求）
```bash
python3 "$SKILL_DIR/scripts/build_result.py" \
  --case-json /input/case.json --task-md /input/task.md \
  --parsed /app/work/parsed.json --glossary /app/work/glossary.json \
  --translations /app/work/translations.json --verification /app/work/verification.json \
  --fix-log /app/work/fixlog.json -o /app/output/result.json \
  --report-dir /app/output --requests-used <已用请求数>

python3 "$SKILL_DIR/scripts/validate_result.py" /app/output/result.json --case-json /input/case.json
```
- result.json 结构见 references/output-contract.md §3：契约字段镜像到根层、`contract_completion`
  逐字段记录、status 由「提取状态 + 未译段落 + verification 结果」共同决定。
  **机械校验必须已执行**：verification.status=not_run 时最高只能给 partial（不能 success）。
- 同时生成 `/app/output/bilingual_report.md`（双语对照）与 `/app/output/correction_report.md`
  （校验与修正），格式见 templates/。
- `validate_result.py` 退出码非 0 必须修复后再交付；契约字段为显式 `missing_information` 时
  以 note 形式通过（exit 0）——这是诚实声明，不算失败；字段缺失/null 才判失败。

### Step 7 交付前自查（10 项，逐项打勾写进 result.execution）
1. ✅ output_contract 每个字段根层有值（无 null、无空）？ 2. ✅ case_id 与 case.json 一致？
3. ✅ 每段有 evidence.page + 逐字 quote？ 4. ✅ 关键数字能在该段原文逐字找到？
5. ✅ 图/表题注齐全、编号与原文一致？ 6. ✅ 公式原样保留？ 7. ✅ 参考文献编号与正文引用一致？
8. ✅ 否定/因果/让步无颠倒丢失？ 9. ✅ 未译/不确定/OCR 低置信全部显式列出？
10. ✅ status 与上述事实一致？

## 3. Validation（校验清单）

| # | 校验 | 方式 | 通过标准 |
|---|---|---|---|
| 1 | 段落全 | `verify_translation.py` V1 | ID 与原文一一对应，无缺/重/乱序 |
| 2 | 数字/单位 | V2/V3（规范化比较） | 源段数字与单位集合 ⊆ 译文，计数一致 |
| 3 | 公式 | V4 | 数学片段在译文中逐字保留 |
| 4 | 引用/图表编号 | V5/V6 | `[n]`、`(Author, year)`、Fig./Table 编号保留 |
| 5 | 术语一致 | V7 | 锁定 zh 在各出现段译文出现（或显式 uncertain） |
| 6 | 关系提示词 | V8（软）+ Step 5 语义复核 | 否定/限定/因果/让步无丢失、无颠倒 |
| 7 | 完整性 | V9 + V10 + V11 | 无长度异常；uncertain 全部收集；句对齐全 |
| 8 | 可核验性 | V12 + 报告 | 每段有至少一条译法依据（术语/公式/指代消歧） |
| 9 | 契约合规 | `validate_result.py` | 契约字段齐、case_id 对、状态枚举合法、证据齐全 |
| 10 | 报告 | 文件存在性 | bilingual/correction 报告与 result.json 一致 |
| 11 | 包健康 | `tests/selftest.py`（本地） | 全链路 PASS + 包装限制合规 |

## 4. Failure modes（症状 → 处置 → 状态）

| 症状 | 探测 | 处置 | status |
|---|---|---|---|
| 扫描件/无文字层 | parsed.stats.needs_ocr_pages 非空 | ocr-tool OCR + `--ocr-dir` 合并；OCR 不可用 → 该页 untranslated | partial；全文无文本且无 OCR → unable_to_determine |
| 个别页损坏 | 页字符数 < 50 | pdf-render-tool 目检；记 errors（页号+原因），其余页继续 | partial |
| 多栏串行 | 段落行序异常 | 按栏重排该页 paragraphs 后重跑 V1 | 修复 → 正常；否则 partial |
| 公式为图片 | 公式行无字符有图块 | 保留占位+编号，不猜内容 | 注明；关键公式缺失 → partial |
| 表格为图片/碎片 | 表格区乱序碎片 | 可见文本整段译；不可读 → 标 untranslated+页码 | partial |
| 未识别缩写 | 术语无展开式 | 全文检索展开式；仍无 → zh=原文缩写，notes 说明 | 不降级 |
| 参考文献缺条目 | citations.missing_numbers | 如实列 uncertainty.material_gaps，不编造 | 任务要求译文献 → partial |
| 指代无法消歧 | 复核不确定 | 保留模糊指代 + uncertain | 不降级 |
| 翻译请求失败 | 请求异常 | 重试 1 次；仍失败该批 untranslated，继续 | partial |
| 预算耗尽 | 请求数≥60 或时间>750s | 立即 Step 6 打包已译部分；errors 记录耗尽点 | partial |
| /input 缺失/不可读 | 打开失败 | errors 记录原因，不虚构内容 | unable_to_determine |
| 输出目录不可写 | 写失败 | 回退 /app/work/output；再失败记 errors | failed |

完整版见 references/error-handling.md（含人工接管点清单）。

## 5. 中间格式（接口契约）

- `parsed.json`：段落（ID/页/节/kind/text/evidence/continued）、图/表、公式、参考文献、统计。
- `glossary.json`：term/abbrev/zh/definition/frequency/sources[]/confidence/variants[]/notes。
- `translations.json`：`{meta, paragraphs: {ID: {zh, sentences[], notes[], uncertain[], translation_status}}}`。
- `verification.json`：`{status, summary, checks[], issues[], paragraph_results}`。
- 全部 schema 与字段含义：references/output-contract.md §2；翻译规则：
  references/translation-guidelines.md；术语策略：references/terminology-policy.md；
  校验准则：references/verification-guidelines.md。

## 6. 预算与节奏（64 请求 / 900 秒 / 16384 token）

| 阶段 | 模型请求 | 产物 | 失败对策 |
|---|---|---|---|
| Step 0-1 读取+抽取 | 0 | parsed.json | 4 层回退 + OCR |
| Step 2 术语定稿 | 1 | glossary.json 锁定 | 种子词表兜底 |
| Step 3 分批翻译 | ≤ 20（4–8 批典型） | translations.json 增量 | 批失败重试 1 次后跳过 |
| Step 4 机械校验 | 0 | verification.json | 纯本地计算 |
| Step 5 复核+修正 | ≤ 4 | fixlog.json | 2 轮后转人工确认项 |
| Step 6-7 组装+自查 | 0 | result.json+报告 | validate 非 0 修复 |
| 缓冲 | ≤ 6 | — | 应急重译/补充复核 |

- 每步结束立即落盘；剩余时间 < 150 秒或请求 < 6 次时，跳过非必要步骤直接打包 partial。
- 任务范围超大（>200 段）时：严格按 task.md 范围优先翻译，其余段落显式 untranslated 并注明。
