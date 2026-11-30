# 输出契约（output-contract）与中间格式定义

本文件定义本 Skill 的**输入输出契约**、**中间产物格式**、**result.json 规范 schema** 与**证据格式**。
运行时以 `/input/case.json` 的 `output_contract` 为准；本 schema 为兜底与补全，契约字段会镜像到
result 根层，且**每个契约字段都必须有值**（无对应产物的字段填 `missing_information` 对象，绝不静默丢弃）。

## 1. 运行时路径契约

| 路径 | 作用 | 约定 |
|---|---|---|
| `/input/case.json` | 案例定义：`case_id`、任务、`output_contract` | 只读；第一步读取 |
| `/input/task.md` | 任务说明：翻译范围、源/目标语言、质量要求 | 只读 |
| `/input/` 下其他文件 | 科研材料（论文 PDF/TXT 等） | 只读，实际读取内容 |
| `/app/work/` | 中间产物（parsed/glossary/translations/verification） | 可写，不污染 input/output |
| `/app/output/` | 最终结果：`result.json` + 双语报告等 | 可写，最终交付 |
| 若上述路径不存在 | 回退到 `$PWD/input`、`$PWD/work`、`$PWD/output` | 本地自测用 |

## 2. 中间格式（全部 UTF-8 JSON，脚本链按此衔接）

### 2.1 `parsed.json`（scripts/extract_pdf.py 产出）

```json
{
  "status": "ok|partial|ocr_needed|failed",
  "method": "pymupdf|pdfminer|pdftotext|builtin|plaintext|pymupdf+ocr|...",
  "files": [{"name":"paper.pdf","bytes":123,"sha256":"..."}],
  "metadata": {"title":"...","authors":["..."],"venue":"...","doi":"...","abstract_en":"..."},
  "sections": [{"name":"Abstract","page":1,"order":0}],
  "paragraphs": [
    {"id":"P001-01","page":1,"section":"Abstract","kind":"body|heading|caption|formula|table_text|ref_entry",
     "col":0,"text":"...","bbox":[x0,y0,x1,y1],"continued":false,"continuation_of":null,
     "evidence":{"page":1,"block":2,"quote":"..."}}
  ],
  "figures_tables": [{"id":"Fig. 1","type":"figure|table","page":2,"bbox":[...],"caption_en":"..."}],
  "formulas": [{"id":"eq-01","page":3,"text":"E = mc^2","raw":"..."}],
  "citations": {"in_text":["[12]","(Smith, 2019)"],
                "bibliography":[{"n":1,"entry":"Authors, Title, Venue, Year.","page":8}]},
  "stats": {"pages":10,"chars":32100,"text_ratio":0.97,"low_text_pages":[],"needs_ocr_pages":[]},
  "warnings": ["page 5: scanned, no text layer"]
}
```

- **段落 ID 规则**：`P{page:03d}-{seq:02d}`，按（页 → 栏 → y → x）排序生成，跨页段落在两页各成一条、
  以 `continued` / `continuation_of` 互链，ID 保持稳定可复现（重复运行产出相同 ID）。
- `evidence.quote` 必须能在原文件中逐字找到（供证据回查）。

### 2.2 `glossary.json`（scripts/extract_terms.py 产出，Agent 填 `zh` 后锁定）

```json
{
  "terms": [
    {"term":"convolutional neural network","type":"multiword","abbrev":"CNN",
     "zh":"卷积神经网络","definition":"...","domain":"ML","frequency":9,
     "sources":["P001-01","P003-02"],"in_title":true,
     "confidence":"high|medium|low","variants":["CNN","convnet"],"notes":""}
  ],
  "stats":{"candidates":42,"seeded":8,"filled":42,"unfilled":0}
}
```

### 2.3 `translations.json`（Agent 逐批翻译写入；本 Skill 的核心交接格式）

```json
{
  "meta": {"source_lang":"en","target_lang":"zh-CN","glossary_locked":true,
           "batches":[{"batch":1,"paragraphs":["P001-01"],"tokens_used":null}],
           "notes":[]},
  "paragraphs": {
    "P001-01": {
      "zh": "……（完整译文）",
      "sentences": [{"en":"...","zh":"..."}],
      "notes": ["把 X 译为 Y，依据术语表第 N 条"],
      "uncertain": ["某处表达歧义，原文保留待人工确认"],
      "translation_status": "translated|untranslated|partial"
    }
  }
}
```

- `zh` 与 `sentences[].zh` 必须与源段落**等量信息**：数字/单位/公式/引用/图表编号原样保留，不增不减。
- 不确定处用 `uncertain` 记录并在译文中保留原文（如「…（原文：…）」），**不允许静默改写**。
- `translation_status`：`translated`（完整）/ `untranslated`（zh 留空）/ `partial`（有 zh 但不完整——
  **partial 的 zh 会保留进 result**，不会丢弃）。

### 2.4 `verification.json`（scripts/verify_translation.py 产出）

```json
{
  "status": "pass|partial|fail",
  "summary": {"pass":8,"warn":2,"fail":1,"critical":0,"major":1,"minor":2},
  "checks": [
    {"id":"para_completeness","result":"pass|warn|fail","detail":"...","issues":[]}
  ],
  "issues": [
    {"location":"P003-02","type":"number_missing","severity":"critical|major|minor",
     "source_excerpt":"0.05 mg/L","translation_excerpt":"0.5 mg/L",
     "detail":"数字 0.05 未在译文中出现","proposed":"改为 0.05"}
  ],
  "paragraph_results": {"P003-02":{"status":"ok|flagged","issues":["number_missing"]}}
}
```

## 3. result.json 规范 schema（`/app/output/result.json`）

```json
{
  "case_id": "字符串，必须与 /input/case.json 一致",
  "status": "success|partial|unable_to_determine|failed",
  "case_status": "complete|incomplete|blocked|failed",
  "extraction": {"status":"ok|partial|ocr_needed|failed","method":"...","pages":10,
                 "document_structure":{"title":"...","authors":["..."],"abstract":true,
                   "sections":[{"name":"Abstract","page":1}],
                   "figure_captions":["Fig. 1 | p2"],"tables":["Table 1 | p4"],
                   "formulas":["eq-01 | p3"],"references":[{"n":1,"page":8}]}},
  "input": {"files":[{"name":"...","path":"...","bytes":123,"sha256":"..."}],
            "task_summary":"来自 task.md 的任务要点","languages":{"source":"en","target":"zh-CN"}},
  "metadata": {"title":"...","authors":["..."],"venue":"...","doi":"...",
               "abstract_en":"...","abstract_zh":"..."},
  "glossary": [{"term":"...","abbrev":"...","zh":"...","domain":"...","frequency":9,
                "sources":["P001-01"],"confidence":"high","notes":""}],
  "paragraphs": [
    {"id":"P001-01","page":1,"section":"Abstract","kind":"body",
     "source_en":"...","translation_zh":"...","translation_status":"translated|untranslated|partial",
     "sentence_pairs":[{"en":"...","zh":"..."}],
     "evidence":{"page":1,"quote":"..."},
     "notes":[],"uncertain":[],
     "verification":{"status":"ok|flagged","issues":[]}}
  ],
  "figures_tables": [{"id":"Fig. 1","type":"figure","page":2,
                      "caption_en":"...","caption_zh":"由题注段落的译文自动回填","referred_in":[]}],
  "formulas": [{"id":"eq-01","page":3,"math":"E = mc^2","preserved_in":["P003-02"],"status":"preserved"}],
  "citations": {"in_text_preserved":true,
                "bibliography":[{"n":1,"entry":"...","page":8}],
                "issues":[]},
  "verification": {"status":"pass|partial|fail","summary":{"pass":8,"warn":2,"fail":1},
                   "checks":[],"issues":[],
                   "corrections":[{"location":"P003-02","issue":"...","severity":"major",
                                   "original":"...","proposed":"...","status":"applied|pending|rejected"}]},
  "uncertainty": {"untranslated":[],"ambiguous_terms":[],"ocr_low_confidence":[],
                  "human_confirmation_items":[],"material_gaps":[]},
  "change_log": [{"step":"...","what":"...","why":"..."}],
  "errors": [],
  "execution": {"skill":"scientific-literature-translation","skill_version":"1.0.0",
                "model_requests_used":12,"work_dir":"/app/work","files_produced":["..."]},
  "<output_contract 字段镜像>": "契约中每个字段都会出现在根层，见下"
}
```

### 3.1 契约字段镜像规则（必读）

1. 解析 `/input/case.json` 的 `output_contract`，得到必填字段名列表（`case_id` 恒必填）。
2. 对每个契约字段：
   - 若与本 schema 字段同名 → 直接填入本 schema 的对应值；
   - 若为 `glossary/paragraphs/verification/...` 等子结构名 → 填对应子结构；
   - 否则在根层镜像该字段，值为 `{"status":"missing_information","reason":"..."}`（**不空、不删、不编造**）。
3. 逐字段核对写入 `result["contract_completion"]`：`{字段名: "filled"|"missing_information"}`。
4. `case_status` 由契约完成度决定：全部 filled → `complete`；有 missing_information → `incomplete`；
   材料缺失无法给出 → `blocked`；运行异常中断 → `failed`。
   注意 `parse/status` 与 `case_status` 分开：解析成功不代表契约答完。

### 3.2 status 判定规则（由校验结果决定，不由乐观决定）

| 条件 | status |
|---|---|
| 文档可读、任务要求段落全部已译、**机械校验已执行**（verification.status 为 pass 或 partial，即无 fail、无 critical/major 问题；minor 提示已记录在案） | `success` |
| 有部分段落未译 / verification 为 fail 或 not_run / 存在 critical/major 问题 / OCR 页面缺文本 | `partial`（必须列出边界） |
| 文档完全无法可靠提取（全文扫描且 OCR 不可用、文件损坏、格式不明） | `unable_to_determine` |
| 组装过程抛出未处理异常（build_result 会写入最小 failed 结果并记录异常） | `failed` |

- **机械校验是 success 的必要条件**：verification.status=not_run 时最高只能给 partial。
- `success` 之外的情况，`uncertainty` 与 `errors` 必须说明原因与可人工接管的位置。
- **禁止**在翻译失败或未翻译时声称成功；**禁止**虚构缺失的材料内容。

## 4. 证据与定位格式（可核验性的核心）

- 每个段落：`evidence = {page, quote}`，quote 为原文逐字片段（50–200 字符）。
- 每个关键论断/数字：可从段落 `source_en` 中逐字检索到；验证脚本会抽查「译文中每个关键数字都能在
  原文对应段找到」的逆过程不成立时打 warning（防止译者新增数字）。
- 图表：`figures_tables[].page` + 题注原文；公式：`formulas[].math` 为原文记号，译文必须原样保留。
- 参考文献：`citations.bibliography[].n` 与正文 `[n]` 标记一一对应；译文保留原编号。
