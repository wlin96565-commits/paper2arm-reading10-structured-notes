#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
qc_validate.py — 结构化笔记的机械质检（paper-structured-notes 技能脚本，Step 6）。

用法：
    python qc_validate.py --app-output /app/output --work /app/work \
        --case /input/case.json --out /app/output/quality/qc_report.json

12 项检查（每项 pass / fail / info + 问题清单）：
  1  contract_fields     output_contract 的每个键都出现在 result.json 且类型一致
  2  anchor_pages        所有证据锚点页码在 [1, page_count] 内（page_count 未知时 info）
  3  quotes_present      status=reported/calculated 的条目必须有非空原文引句
  4  number_sourcing     status=reported 的参数值中的数字必须能在其引句里找到
  5  fig_table_refs      锚点引用的 Fig./Table 编号存在于 paper_map 编号清单
  6  artifacts_exist     result.artifacts 指向的文件真实存在
  7  status_consistency  result.status=success 时关键检查必须全部通过且无未处理冲突
  8  conflicts_registered 同名参数不同值必须登记冲突（conflicts_with / uncertainty.conflicts）
  9  section_coverage    paper_map 的每个章节都有节笔记或明确 skip 原因
 10  figure_honesty      figure_comparison 的复现级别诚实（exact 需原始数据，unable 需原因）
 11  card_fields_complete 卡片 17 个固定字段全部给出（Not reported/Uncertain 须带 reason）
 12  requirement_coverage 每条任务要求都有覆盖矩阵条目（met/partial/missing + 位置/原因）

退出码：0 = 无关键失败（1/2/3/7）；1 = 存在关键失败。报告无论成败都写出。
仅依赖 Python 标准库。文件缺失时该检查 fail 并注明，不崩溃。
"""
import argparse
import json
import os
import re
import sys

NUM_RE = re.compile(r"\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")
ANCHOR_PAGE_RE = re.compile(r"(?:^|\|)\s*p(\d+)\s*(?:\||$)")


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"__missing__": True, "__path__": path}
    except Exception as exc:
        return {"__error__": str(exc), "__path__": path}


def type_matches(value, declared):
    """declared 形如 'string' / 'array' / 'object' / 'number' / 'boolean' / 'success|partial|failed'。"""
    d = str(declared).split("|")[0].strip().lower()
    if d in ("string", "str"):
        return isinstance(value, str)
    if d in ("number", "numeric", "float", "int", "integer"):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if d in ("bool", "boolean"):
        return isinstance(value, bool)
    if d in ("array", "list", "array of"):
        return isinstance(value, list)
    if d in ("object", "dict", "map"):
        return isinstance(value, dict)
    return True  # 无法识别类型声明时不误报


def iter_items(node):
    """产出 (parent_label, item) 用于统一遍历卡片与索引。"""
    if isinstance(node, list):
        for i, x in enumerate(node):
            yield "[%d]" % i, x
    elif isinstance(node, dict):
        for k, v in node.items():
            yield k, v


def collect_evidence_objects(root, out):
    """递归收集所有含 evidence 的对象与含 anchor/quote 的字典。"""
    if isinstance(root, dict):
        if isinstance(root.get("evidence"), list):
            out.append(root)
        if isinstance(root.get("anchor"), str) or isinstance(root.get("quote"), str):
            out.append(root)
        for v in root.values():
            collect_evidence_objects(v, out)
    elif isinstance(root, list):
        for v in root:
            collect_evidence_objects(v, out)


def anchor_parts(anchor):
    """拆 '[file | pN | §title | loc]'；返回 {file, page, section, loc}。"""
    if not isinstance(anchor, str) or not anchor.strip().startswith("["):
        return None
    inner = anchor.strip().strip("[]")
    parts = [p.strip() for p in inner.split("|")]
    res = {"file": None, "page": None, "section": None, "loc": None}
    if parts:
        res["file"] = parts[0] or None
    for p in parts[1:]:
        if p.lower().startswith("p") and p[1:].isdigit():
            res["page"] = int(p[1:])
        elif p.startswith("\u00a7") or p.lower().startswith("sec"):
            res["section"] = p.lstrip("\u00a7").strip()
        else:
            res["loc"] = p
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="结构化笔记机械质检")
    ap.add_argument("--app-output", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    checks = []
    def add(check_id, name, passed, detail, issues=None):
        checks.append({"id": check_id, "name": name, "pass": passed,
                       "detail": detail, "issues": issues or []})

    out_root = os.path.abspath(args.app_output)
    work_root = os.path.abspath(args.work)

    case = load_json(args.case)
    result = load_json(os.path.join(out_root, "result.json"))
    paper_map = load_json(os.path.join(work_root, "paper_map.json"))
    card = load_json(os.path.join(out_root, "notes", "card.json"))
    index = load_json(os.path.join(out_root, "notes", "knowledge_index.json"))
    sindex = load_json(os.path.join(out_root, "notes", "sections_index.json"))
    sections_dir = os.path.join(out_root, "notes", "sections")

    # ---- 1 contract_fields ----
    issues = []
    if "__missing__" in result:
        add("1", "contract_fields", False, "result.json 不存在", [])
    elif "__missing__" in case:
        add("1", "contract_fields", False, "case.json 不存在，无法校验契约", [])
    else:
        contract = case.get("output_contract")
        if not isinstance(contract, dict) or not contract:
            add("1", "contract_fields", None,
                "case.json 未声明 output_contract，跳过（按兜底 schema 检查 case_id）",
                [])
        else:
            for key, declared in contract.items():
                if key not in result:
                    issues.append("result.json 缺少契约字段 %r（声明类型 %s）" % (key, declared))
                elif not type_matches(result[key], declared):
                    issues.append("契约字段 %r 类型不符：声明 %s，实际 %s"
                                  % (key, declared, type(result[key]).__name__))
            add("1", "contract_fields", not issues,
                "output_contract 键 %d 个，问题 %d 个" % (len(contract), len(issues)), issues)
        if not result.get("case_id"):
            issues.append("result.json 缺少非空 case_id")
            add("1b", "case_id", False, "case_id 缺失或为空", issues)

    # ---- 2 anchor_pages ----
    page_count = None
    if "__missing__" not in paper_map and "__error__" not in paper_map:
        page_count = paper_map.get("page_count")
    ev_objs = []
    for doc in (card, index, result):
        if "__missing__" not in doc and "__error__" not in doc:
            collect_evidence_objects(doc, ev_objs)
    issues, no_page = [], []
    bad_anchor_fmt = 0
    for obj in ev_objs:
        anchors = []
        if isinstance(obj.get("evidence"), list):
            anchors.extend(e.get("anchor") for e in obj["evidence"] if isinstance(e, dict) and e.get("anchor"))
        if isinstance(obj.get("anchor"), str):
            anchors.append(obj["anchor"])
        for anchor in anchors:
            parts = anchor_parts(anchor) if anchor else None
            if parts is None:
                bad_anchor_fmt += 1
                continue
            if parts["page"] is None:
                no_page.append(anchor)
                continue
            if page_count is not None and not (1 <= parts["page"] <= page_count):
                issues.append("页码越界: %s（文档共 %s 页）" % (anchor, page_count))
    detail = "锚点 %d 个；越界 %d 个；无页码 %d 个；格式异常 %d 个" % (
        len(ev_objs), len(issues), len(no_page), bad_anchor_fmt)
    if page_count is None:
        add("2", "anchor_pages", None, detail + "（page_count 未知，页码无法校验）", issues)
    else:
        add("2", "anchor_pages", not issues, detail, issues)

    # ---- 3 quotes_present ----
    issues = []
    for obj in ev_objs:
        status = obj.get("status") if isinstance(obj, dict) else None
        if status in ("reported", "calculated"):
            evs = obj.get("evidence", [])
            own_quote = str(obj.get("quote", "") or "").strip()
            label = obj.get("term") or obj.get("name") or obj.get("claim") or obj
            if isinstance(evs, list) and evs:
                if not any(isinstance(e, dict) and e.get("quote", "").strip() for e in evs) and not own_quote:
                    issues.append("status=%s 但所有引句为空: %r" % (status, label))
            elif not own_quote:
                issues.append("status=%s 但无引句: %r" % (status, label))
    add("3", "quotes_present", not issues, "reported/calculated 条目 %d 个，缺引句 %d 个" % (
        sum(1 for o in ev_objs if o.get("status") in ("reported", "calculated")), len(issues)), issues)

    # ---- 4 number_sourcing ----
    issues = []
    def check_numbers(name, value, quote):
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            return
        sv = str(value)
        nums = NUM_RE.findall(sv)
        if not nums:
            return
        q = str(quote or "")
        missing = [n for n in nums if n not in q]
        if missing:
            issues.append("参数 %r 的值 %r 中数字 %s 未出现在引句中（若为换算请标 calculated）"
                          % (name, sv, missing))
    if "__missing__" not in card and "__error__" not in card:
        for p in (card.get("key_parameters") or {}).get("value", []) or []:
            if isinstance(p, dict):
                q = ""
                if isinstance(p.get("evidence"), list) and p["evidence"]:
                    q = p["evidence"][0].get("quote", "")
                q = q or p.get("quote", "")
                if p.get("status") == "reported":
                    check_numbers(p.get("name"), p.get("value"), q)
    if "__missing__" not in index and "__error__" not in index:
        items = index if isinstance(index, list) else index.get("entries", [])
        for it in items or []:
            if isinstance(it, dict) and it.get("type") == "parameter" and it.get("status") == "reported":
                q = ""
                if isinstance(it.get("evidence"), list) and it["evidence"]:
                    q = it["evidence"][0].get("quote", "")
                check_numbers(it.get("term"), it.get("value", it.get("definition")), q)
    add("4", "number_sourcing", not issues, "未溯源数字 %d 处" % len(issues), issues)

    # ---- 5 fig_table_refs ----
    issues = []
    fig_nums = set()
    tab_nums = set()
    if "__missing__" not in paper_map and "__error__" not in paper_map:
        for f in paper_map.get("figures", []) or []:
            n = str(f.get("num", ""))
            if n:
                fig_nums.add(n)
        for t in paper_map.get("tables", []) or []:
            n = str(t.get("num", ""))
            if n:
                tab_nums.add(n)
    for obj in ev_objs:
        anchors = []
        if isinstance(obj.get("evidence"), list):
            anchors.extend(e.get("anchor") for e in obj["evidence"] if isinstance(e, dict) and e.get("anchor"))
        if isinstance(obj.get("anchor"), str):
            anchors.append(obj["anchor"])
        for anchor in anchors:
            parts = anchor_parts(anchor) if anchor else None
            if not parts or not parts["loc"]:
                continue
            loc = parts["loc"]
            m = re.match(r"(?:Fig\.?|Figure)\s*(\d+)", loc)
            if m and fig_nums and m.group(1) not in fig_nums:
                issues.append("引用了不存在的图 %s: %s" % (m.group(1), anchor))
            m = re.match(r"Table\s*(\d+)", loc)
            if m and tab_nums and m.group(1) not in tab_nums:
                issues.append("引用了不存在的表 %s: %s" % (m.group(1), anchor))
    if not fig_nums and not tab_nums:
        add("5", "fig_table_refs", None, "paper_map 无图/表编号清单，跳过", issues)
    else:
        add("5", "fig_table_refs", not issues, "图 %d / 表 %d；引用异常 %d 处" % (
            len(fig_nums), len(tab_nums), len(issues)), issues)

    # ---- 6 artifacts_exist ----
    issues = []
    if "__missing__" not in result:
        arts = result.get("artifacts")
        if isinstance(arts, dict):
            for key, val in arts.items():
                if isinstance(val, str) and val:
                    local = val
                    for prefix in ("/app/output/", "/app/work/"):
                        if val.startswith(prefix):
                            local = os.path.join(
                                out_root if "output" in prefix else work_root,
                                val[len(prefix):])
                    if not os.path.exists(local):
                        # 本报告自身在运行结束时才写出，不作为缺失产物
                        if os.path.abspath(local) == os.path.abspath(args.out):
                            continue
                        issues.append("产物不存在: %s -> %s" % (key, val))
        elif isinstance(arts, list):
            for val in arts:
                if isinstance(val, str) and not os.path.exists(val):
                    issues.append("产物不存在: %s" % val)
    add("6", "artifacts_exist", not issues, "产物路径缺失 %d 个" % len(issues), issues)

    # ---- 7 status_consistency ----
    status = result.get("status") if "__missing__" not in result else None
    if status == "success":
        passed_ids = {c["id"] for c in checks if c["pass"] is True}
        bad = [c["id"] for c in checks if c["pass"] is False]
        unc = (result.get("uncertainty") or {}).get("conflicts", []) if isinstance(result.get("uncertainty"), dict) else []
        mr = result.get("main_result")
        has_main = isinstance(mr, dict) and str(mr.get("answer_summary", "") or "").strip()
        ok = not bad and not unc and "1" in passed_ids and bool(has_main)
        extra = [] if has_main else ["main_result 缺失或 answer_summary 为空"]
        add("7", "status_consistency", ok,
            "status=success；关键检查失败: %s；未处理冲突: %s；%s" % (bad, len(unc), ";".join(extra) or "main_result OK"), bad)
    else:
        add("7", "status_consistency", True, "status=%r（非 success，无需全过）" % status, [])

    # ---- 8 conflicts_registered ----
    issues = []
    def params_from_card(c):
        for p in (c.get("key_parameters") or {}).get("value", []) or []:
            if isinstance(p, dict) and p.get("name"):
                yield p.get("name"), str(p.get("value", ""))
    def params_from_index(idx):
        items = idx if isinstance(idx, list) else idx.get("entries", [])
        for it in items or []:
            if isinstance(it, dict) and it.get("type") == "parameter" and it.get("term"):
                yield it.get("term"), str(it.get("value", it.get("definition", "")))
    by_name = {}
    for name, val in params_from_card(card):
        by_name.setdefault(name, set()).add(val)
    for name, val in params_from_index(index):
        by_name.setdefault(name, set()).add(val)
    for name, vals in by_name.items():
        if len(vals) > 1:
            # 同名不同值：检查是否登记了冲突
            conflicts = (result.get("uncertainty") or {}).get("conflicts", []) if "__missing__" not in result else []
            joined = " ".join(str(x) for x in conflicts).lower()
            if name.lower() not in joined:
                issues.append("同名参数 %r 出现多个值 %s 且未登记冲突" % (name, sorted(vals)))
    add("8", "conflicts_registered", not issues, "同名异值未登记 %d 处" % len(issues), issues)

    # ---- 9 section_coverage ----
    issues = []
    if "__missing__" in paper_map or "__error__" in paper_map:
        add("9", "section_coverage", None, "paper_map 不存在，跳过", [])
    else:
        secs = paper_map.get("sections", []) or []
        done = set()
        if os.path.isdir(sections_dir):
            for fn in os.listdir(sections_dir):
                m = re.match(r"s(\d+)", fn)
                if m:
                    done.add("s" + m.group(1))
        skipped = {}
        if "__missing__" not in sindex:
            for s in sindex.get("sections", []) if isinstance(sindex, dict) else sindex:
                if isinstance(s, dict) and s.get("section_id") and s.get("skipped_reason"):
                    skipped[s["section_id"]] = s["skipped_reason"]
        for sec in secs:
            sid = sec.get("id")
            if sid and sid not in done and sid not in skipped:
                issues.append("章节 %s(%s) 无笔记且无 skip 原因" % (sid, sec.get("title")))
        add("9", "section_coverage", not issues,
            "章节 %d 个；缺笔记未登记 %d 个" % (len(secs), len(issues)), issues)

    # ---- 10 figure_honesty ----
    issues = []
    fc = None
    if "__missing__" not in result and isinstance(result.get("artifacts"), dict):
        fc_path = result["artifacts"].get("figure_comparison")
        if fc_path:
            local = fc_path
            if fc_path.startswith("/app/output/"):
                local = os.path.join(out_root, fc_path[len("/app/output/"):])
            fc = load_json(local)
    if fc is None and os.path.exists(os.path.join(out_root, "figures", "figure_comparison.json")):
        fc = load_json(os.path.join(out_root, "figures", "figure_comparison.json"))
    if fc is None or "__missing__" in fc:
        add("10", "figure_honesty", None, "无图对比产物（本任务可能不要求复现图）", [])
    else:
        level = fc.get("level")
        ds = fc.get("data_source") or {}
        if level == "exact" and ds.get("kind") != "raw_data_file":
            issues.append("level=exact 但 data_source.kind=%s（无原始数据不得标 exact）" % ds.get("kind"))
        if level == "exact" and ds.get("path") and not os.path.exists(
                ds["path"] if os.path.isabs(ds["path"]) else os.path.join(out_root, ds["path"])):
            issues.append("level=exact 的原始数据文件不存在: %s" % ds.get("path"))
        if level == "unable" and not fc.get("reason_when_unable"):
            issues.append("level=unable 但未给 reason_when_unable")
        add("10", "figure_honesty", not issues, "level=%s；问题 %d 个" % (level, len(issues)), issues)

    # ---- 11 card_fields_complete ----
    REQUIRED_CARD_FIELDS = [
        "bibliographic", "background", "research_problem", "objectives_and_hypotheses",
        "datasets_and_samples", "materials_and_equipment", "methodology",
        "independent_variables", "dependent_variables", "key_parameters",
        "equations_and_methods", "main_quantitative_results", "key_findings",
        "author_conclusions", "premises_and_conditions", "limitations", "future_directions",
    ]
    issues = []
    if "__missing__" in card or "__error__" in card:
        add("11", "card_fields_complete", False, "card.json 不存在", [])
    else:
        for field in REQUIRED_CARD_FIELDS:
            f = card.get(field)
            if not isinstance(f, dict):
                issues.append("卡片缺字段 %r" % field)
                continue
            val = f.get("value")
            status = f.get("status")
            empty = val is None or val == "" or val == []
            if empty and status not in ("not_reported", "uncertain"):
                issues.append("卡片字段 %r 值为空且未标 not_reported/uncertain" % field)
                continue
            if empty and status in ("not_reported", "uncertain") and not str(f.get("reason", "")).strip():
                issues.append("卡片字段 %r 标 %s 但无 reason" % (field, status))
        add("11", "card_fields_complete", not issues,
            "卡片字段 %d 个；问题 %d 个" % (len(REQUIRED_CARD_FIELDS), len(issues)), issues)

    # ---- 12 requirement_coverage ----
    issues = []
    reqs = []
    if "__missing__" not in result:
        ts = result.get("task_summary")
        if isinstance(ts, dict):
            reqs = [r for r in ts.get("requirements", []) or [] if str(r).strip()]
        cov = result.get("requirement_coverage")
        if isinstance(cov, list) and reqs:
            covered = {str(e.get("requirement", "")) for e in cov if isinstance(e, dict)}
            for r in reqs:
                if r not in covered:
                    issues.append("任务要求 %r 无覆盖矩阵条目" % r)
                    continue
                entry = next(e for e in cov if isinstance(e, dict) and e.get("requirement") == r)
                st = entry.get("status")
                if st not in ("met", "partial", "missing"):
                    issues.append("覆盖条目 %r 的 status 非法: %r" % (r, st))
                elif st == "missing" and not str(entry.get("note", "")).strip():
                    issues.append("覆盖条目 %r 标 missing 但无 note" % (r))
                elif st != "missing" and not str(entry.get("where", "")).strip():
                    issues.append("覆盖条目 %r 标 %s 但无 where（回答位置）" % (r, st))
    if reqs:
        add("12", "requirement_coverage", not issues,
            "任务要求 %d 条；问题 %d 个" % (len(reqs), len(issues)), issues)
    else:
        add("12", "requirement_coverage", None, "result.json 未列出任务要求，跳过", [])

    failed = [c["id"] for c in checks if c["pass"] is False]
    info = [c["id"] for c in checks if c["pass"] is None]
    passed = [c["id"] for c in checks if c["pass"] is True]
    report = {
        "generated_by": "qc_validate.py",
        "summary": {"passed": len(passed), "failed": len(failed),
                    "info": len(info), "total": len(checks),
                    "critical_failed": [i for i in failed if i in ("1", "1b", "2", "3", "7", "11", "12")]},
        "checks": checks,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print("qc_report written: %s" % args.out)
    print("passed=%d failed=%s info=%s" % (len(passed), failed, info))
    return 1 if report["summary"]["critical_failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
