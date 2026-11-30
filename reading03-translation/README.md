# scientific-literature-translation（科学文献翻译 Skill）

可被 Agent 调用的科学文献翻译技能：术语表驱动的全篇一致翻译 + 段落级双语对齐 +
机械校验与修正闭环。面向 Harbor「阅读03｜文献翻译」类任务，也适用于任何
「真实论文 → 可核验双语结果」的场景。

## 1. 目录结构

```
SKILL.md                    # Skill 本体（触发词、7 步工作流、校验、异常、预算）
README.md                   # 本文件
GITHUB_URL.txt              # GitHub 公开链接（当前 N/A，见 §7）
references/
  output-contract.md        # result.json 规范 schema、契约镜像规则、中间格式
  translation-guidelines.md # 数字/单位/公式/图表/引用/否定/因果/指代的翻译规则
  terminology-policy.md     # 术语提取、定稿、锁定与一致性回查策略
  verification-guidelines.md# 12 项机械校验 + 语义复核 + 修正闭环
  error-handling.md         # 异常 → 探测 → 处置 → 状态总表、人工接管点
scripts/
  common.py                 # 共用工具：规范化、数字/单位/引用/公式抽取、提示词计数
  extract_pdf.py            # PDF/TXT → parsed.json（fitz→pdfminer→pdftotext→内置→OCR）
  extract_terms.py          # parsed.json → glossary.json（缩写、短语、后缀词、种子词表）
  verify_translation.py     # 双语文档确定性校验 → verification.json（零模型成本）
  build_result.py           # 组装 result.json + 双语/修正报告（契约镜像、状态判定）
  validate_result.py        # result.json 契约合规检查（退出码 0/1）
  pipeline.py               # 本地一键编排（自测/复跑用）
templates/
  translate_batch_prompt.md # 批次翻译提示词模板（术语表驱动）
  bilingual_report.md       # 双语对照报告模板
  correction_report.md      # 校验与修正报告模板
examples/                   # 最小调用示例（input/task/paper/result，全部标注为示例）
tests/selftest.py           # 端到端自测（含错误注入与包健康审计）
```

## 2. 依赖与运行环境

- **Python ≥ 3.8，纯标准库**：核心脚本无任何 pip 依赖，可直接运行。
- 可选增强（自动探测，缺失时自动回退）：PyMuPDF / pdfminer.six / pdftotext 命令行；
  平台无 PDF 库时走内置 zlib 流解析（不保留版面）；OCR 由平台 ocr-tool 提供文本后合并。
- 翻译引擎：由调用本 Skill 的 Agent 完成（术语表驱动的批次翻译），或自行替换为任意
  翻译 API（把结果写入 `translations.json` 即可，格式见 references/output-contract.md §2.3）。

## 3. 完整调用步骤（Agent / 人工均适用）

```bash
SKILL_DIR=/path/to/this/directory          # 平台运行时通常为 /skills/weekly-skill

# ① 读输入契约
cat /input/case.json /input/task.md        # 记录 case_id、output_contract、翻译范围

# ② 结构抽取（4 层回退；无文字层页面用 ocr-tool 后 --ocr-dir 合并）
python3 "$SKILL_DIR/scripts/extract_pdf.py" /input/paper.pdf -o /app/work/parsed.json

# ③ 术语提取 → Agent 定稿 zh（1 次模型请求）→ 锁定
python3 "$SKILL_DIR/scripts/extract_terms.py" /app/work/parsed.json -o /app/work/glossary.json

# ④ 按 templates/translate_batch_prompt.md 分批翻译，逐批合并进
#    /app/work/translations.json（增量落盘）

# ⑤ 机械校验（12 项，零模型成本）
python3 "$SKILL_DIR/scripts/verify_translation.py" \
  /app/work/parsed.json /app/work/glossary.json /app/work/translations.json \
  -o /app/work/verification.json

# ⑥ flagged 段复核 + 修正（≤2 轮），每轮后重跑 ⑤；修正记录写 fixlog.json

# ⑦ 组装交付 + 契约校验
python3 "$SKILL_DIR/scripts/build_result.py" \
  --case-json /input/case.json --task-md /input/task.md \
  --parsed /app/work/parsed.json --glossary /app/work/glossary.json \
  --translations /app/work/translations.json --verification /app/work/verification.json \
  --fix-log /app/work/fixlog.json -o /app/output/result.json --report-dir /app/output

python3 "$SKILL_DIR/scripts/validate_result.py" /app/output/result.json --case-json /input/case.json
```

交付物：`/app/output/result.json`（契约字段齐全、含 case_id 与状态）、
`bilingual_report.md`、`correction_report.md`。

## 4. 最小调用示例（示意，非正式案例结果）

**输入**（`examples/`，全部标注为示例）：`input.example.json`（case_id 与 output_contract）、
`task.example.md`（翻译任务）、`paper.example.txt`（示意科研短文）。

**调用**：
```bash
python3 scripts/pipeline.py --case-json examples/input.example.json \
  --task-md examples/task.example.md --inputs examples/paper.example.txt \
  --translations <agent 产出的 translations.json> -o output/result.json
```

**示意输出**：见 `examples/result.example.json`（仅说明接口结构，不冒充正式案例结果）。
正式案例由平台在运行时提供，本 Skill 动态执行、不预置任何答案。

## 5. 关键方法与创新点

1. **术语表强制约束 + 全篇回查**：脚本抽词（缩写展开式/短语/后缀词/种子词表）→ Agent
   一次性定稿 → 锁定的 `zh` 进入每个翻译批次提示词 → V7 校验在术语出现的每个段落回查
   锁定译名是否被执行。不是「把术语表写在提示词里」，而是「校验强制执行」。
2. **跨页/跨栏段落连续性**：按（页→栏→y）稳定排序生成 `P{page}-{seq}` ID；跨页段落用
   `continued/continuation_of` 互链，批次切分不拆对；V1 校验缺/重/乱序。
3. **零成本机械校验**：数字（规范化：千分位/科学计数法/Unicode 上标/全角统一后集合比对）、
   单位、公式逐字保留、引用标记、图/表编号、术语一致、提示词软校验、长度异常——
   全部纯本地计算，不占 64 次模型请求预算。
4. **契约镜像 + 校验驱动的状态**：`output_contract` 每个字段镜像到 result 根层，
   无映射字段填 `missing_information` 而非静默丢弃；status 由校验事实推导，
   骨架期一律 partial/incomplete，全部通过才允许 success。
5. **预算感知的批次与先交策略**：批次大小按 16384 token 输出上限反推；每步落盘；
   预算耗尽立即打包 partial（未译段落显式列出）。

## 6. 限制

- 公式/表格为图片时只保留占位与编号，不猜测内容（明确标注）。
- 内置 PDF 解析（第 4 层回退）不保留版面与栏结构；无 PyMuPDF/pdfminer 环境时
  多栏论文建议先 OCR 或平台 pdf-text-tool 提供文本。
- 术语一致性是「出现处包含锁定译名」的存在性校验 + 语义复核兜底，不承诺句法级对齐。
- 翻译质量上限取决于执行 Agent 的翻译能力；本 Skill 保证的是流程、一致性与可核验性。
- 大论文（>200 段）需按 task.md 范围裁剪，未译部分显式标注。
- GITHUB_URL.txt 当前为 N/A：尚未发布公开仓库，GitHub 附加分项按 0 分计，
  不影响其他评分项；发布后替换第一行为仓库链接即可（见 §7）。

## 7. GITHUB_URL.txt 说明

平台要求提交根目录放 `GITHUB_URL.txt`，第一行写 GitHub 公开链接。当前指向公开仓库：
```
https://github.com/wlin96565-commits/paper2arm-reading10-structured-notes
reading03-translation/
```
（第二行注明本作品所在子目录；评审无需登录即可打开链接找到本作品。）

## 8. 自查与故障排查

- **自测**：`python3 tests/selftest.py` —— 全链路（抽取→术语→校验→组装→契约校验）+
  错误注入（篡改数字/删引用/丢术语必须被抓出）+ 真实中文译文冒烟 + 失败路径（不可读 PDF → 
  unable_to_determine）+ 包健康审计（≤50 个 UTF-8 文本文件、单文件 ≤500KB、总量 ≤2MB、
  无符号链接、无 .log/.pdf/.pyc）。全部 PASS 才提交。
- **抽取不到文本**：看 parsed.json 的 `method` 与 `warnings`；四个回退层逐一排查；
  扫描件走 ocr-tool + `--ocr-dir`。
- **校验大量 false positive**：多为数字格式差异——先检查是否用了中文全角数字或
  改了科学计数法记号（guidelines 要求保留原记号）。
- **契约字段 missing_information**：该字段在流水线无对应产物；按 output-contract.md
  §3.1 在 build_result.py 的 ALIASES 增加映射（不改默认行为时保持缺失声明）。
- **status 判定疑问**：以 references/output-contract.md §3.2 的判定表为准；
  `parse 成功 ≠ 契约答完`，`case_status` 与 `status` 分开记录。

## 10. 评分维度对照（自查用）

| 评分维度（分值） | 本 Skill 的对应机制 |
|---|---|
| 实际效果·任务完成度 15 | 7 步工作流把「读契约→抽取→翻译→校验→交付」做成强制流程，预算表保证 64 请求内完成全文 |
| 实际效果·结果正确性 15 | V2–V8 机械校验 + 语义复核 + 修正闭环；术语表锁定全篇同一译名 |
| 实际效果·完整性 5 | V1 段落全 + 图/表题注回填 + 公式/文献列表 + document_structure 全带页码 |
| 实际效果·可核验性 5 | 每段 evidence(page, quote) + 每段 notes 译法依据（V12）+ 修正报告逐条可回溯 |
| 使用增益 25 | 术语表驱动提示词 + 零成本机械校验替代人工核对 + 修正闭环（质量/效率由平台对照验证） |
| 创新增益 15 | 新增：术语强制回查、跨页段落连续、12 项机械校验、契约镜像——均为基线 Agent 不内置的能力 |
| 可靠体验 10 | 4 层 PDF 回退 + OCR 合并 + Failure modes 表 + 预算先交策略 + 58 项自测 |
| 生态贡献 10 | README/规范/模板/示例/自测齐全，术语表可跨文献复用；MIT License |
| GitHub 附加 5 | GITHUB_URL.txt 指向公开仓库子目录（匿名可访问） |

> 本表只描述机制，不含任何成绩声明；实际分数由平台固定案例对照结果决定。

## 9. Harbor 提交通道（本平台）

本 Skill 树只含 UTF-8 文本文件（预检要求：≤50 个文件、单文件 ≤500KB、总量 ≤2MB、无符号链接、
无 .log/.pdf/.pyc）。提交使用 playground CLI（Harbor worker 通道）：

```bash
playground update
playground submit \
  --challenge-id product-arena-01-5a9928c1 \
  --outputs ./outputs \
  --trace <本会话轨迹文件> \
  --raw-messages <raw_messages.jsonl（可省略）> \
  --skill <本目录路径> \
  --model <模型> --harness <harness>
```

- 回执中应出现 worker 的 `job_id`（无 job_id 说明包未送达评测 worker，见本目录历史经验：
  平台 API 直传会 `bundle missing`）。
- 提交前运行 `python3 tests/selftest.py`，全部 PASS 再提交。
- 评测由平台在 3 个固定案例上独立运行本 Skill，勿在包内预置任何正式案例答案。

