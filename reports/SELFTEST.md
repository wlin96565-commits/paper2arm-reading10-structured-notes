# 自测报告（SELFTEST）

本报告记录本包在提交前的真实自测执行结果。所有结论以实际执行为准；
未实测项明确标注，不冒充实测。自测环境：Windows 10 + Python 3.11.9
（本机无 PyMuPDF、无 matplotlib；运行时平台的 scientific-python 环境另行提供）。
本报告对应版本 1.1.0（QC 扩至 12 项 + 任务覆盖矩阵 + 卡片完整性硬规则）。

## 1. 静态校验（validate_package.py）

- 10 个 JSON 文件全部可解析（8 个模板 + 2 个示例）；
- SKILL.md frontmatter 有效：`name: paper-structured-notes` + `description`（含中英触发词）；
- 文件数 22、总大小约 88 KB（约束：≤50 文件 / ≤500 KB 每文件 / ≤2 MB 总量），全部 UTF-8 文本，无符号链接；
- SKILL.md / README.md 引用的全部资源路径真实存在；
- 3 个 Python 脚本 `py_compile` 通过。

## 2. paper_inventory.py（真实运行）

命令：`python scripts/paper_inventory.py --input <dir> --out inventory.json`

对含 dummy.txt 与 dummy.pdf（伪造头）的目录运行：正确输出输入文件的
路径/大小/SHA-256/类型；PDF 因本机无 PyMuPDF 输出
`page_count: None` + `notes: pymupdf not available here; use runtime pdf-text-tool for page stats`
——降级路径生效，未谎报页数。

## 3. qc_validate.py（真实运行，12 项，双方向验证）

### 3.1 故障注入夹具（10 处人为缺陷：页码越界 p99、缺引句、数字未溯源、引用不存在的 Fig. 5、
产物路径缺失、status=success 但检查未过、同名参数异值未登记冲突、章节缺笔记、
exact 复现无原始数据、任务要求缺覆盖矩阵条目/partial 无位置）

结果：`passed=2 failed=10 info=0`，退出码 1，关键失败 `['2','3','7','12']` —— **10 处缺陷全部检出**。

### 3.2 干净夹具（全部修复后，含完整 requirement_coverage 与 17 字段卡片）

结果：`passed=11 failed=0 info=1`，退出码 0；`info` 为第 10 项（本夹具无图复现任务，合理跳过）。
—— 干净产物不误报。

结论：12 项机械质检（含卡片完整性、任务覆盖矩阵）的检出能力与通过路径均经实测。

## 4. verify_example.py（真实运行）

运行成功，输出验证报告 JSON：示例输入 [10,12,20] 计算均值 14.0，对比示例报告值 42.0，
`match: no`，`discrepancy: computed=14.0 vs reported=42.0` 并给出可能原因——
演示「计算值与原文不一致时如实记录、不强行匹配」。

## 5. 本机未实测项（诚实声明）

| 项 | 原因 | 运行时处置 |
|---|---|---|
| PyMuPDF 页统计路径 | 本机未安装 fitz | 平台 scientific-python 若含 fitz 则生效；否则同降级路径 |
| pdf-text-tool / pdf-render-tool / ocr-tool / office-renderer | 平台专属工具，本机不存在 | SKILL.md 已按「运行时以实际可用为准」编写，并给出人工降级路径 |
| matplotlib 绘图 | 本机未安装 | 图复现步骤在运行时用 scientific-python 执行；脚本逻辑为标准 matplotlib 用法 |
| 官方三案例端到端 | 官方案例仅平台提供 | 本包不含任何官方案例答案/数据；SKILL.md 工作流按运行时输入执行 |

## 6. 复现本报告

1. `python scripts/verify_example.py`
2. 构建任意 fixtures（结构同 `_tmp/qc_fixture_pass` / `_tmp/qc_fixture_fail`）后运行
   `python scripts/qc_validate.py --app-output <fixture>/app_output --work <fixture>/work
   --case <fixture>/case.json --out <fixture>/app_output/quality/qc_report.json`
3. `python _tmp/validate_package.py`（需与本仓库同目录布局）
