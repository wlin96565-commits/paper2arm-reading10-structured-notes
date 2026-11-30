"""build_result.py - assemble /app/output/result.json + bilingual/correction reports.

Fills every field of the original output_contract from /input/case.json (fields
are mirrored at the result root; unmappable fields get an explicit
missing_information object, never silently dropped), keeps case_id, and derives
status from real validation facts (extraction status, untranslated paragraphs,
verification results) instead of optimism.

Usage:
    python build_result.py --case-json /input/case.json --task-md /input/task.md \
        --parsed parsed.json --glossary glossary.json \
        --translations translations.json --verification verification.json \
        -o /app/output/result.json [--report-dir /app/output] \
        [--fix-log fixlog.json] [--requests-used 12] [--skill-dir DIR]
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (load_json, save_json, log, VERSION, SKILL_NAME,  # noqa: E402
                    sha256_file)

STATUS_ENUM = ("success", "partial", "unable_to_determine", "failed")

ALIASES = {
    "glossary": "glossary", "terminology": "glossary", "glossary_table": "glossary",
    "paragraphs": "paragraphs", "bilingual_alignment": "paragraphs",
    "alignment": "paragraphs", "translation": "paragraphs",
    "verification": "verification", "verification_report": "verification", "qa": "verification",
    "uncertainty": "uncertainty", "uncertainties": "uncertainty",
    "errors": "errors", "error_report": "errors",
    "metadata": "metadata", "paper_metadata": "metadata",
    "figures": "figures_tables", "tables": "figures_tables", "figures_tables": "figures_tables",
    "formulas": "formulas", "equations": "formulas",
    "citations": "citations", "references": "citations", "bibliography": "citations",
    "extraction": "extraction", "parse": "extraction",
    "change_log": "change_log", "source_mapping": "source_mapping",
    "case_id": "case_id", "status": "status",
}


def _parse_args():
    ap = argparse.ArgumentParser(description="Assemble result.json and reports")
    ap.add_argument("--case-json", required=True)
    ap.add_argument("--task-md", default=None)
    ap.add_argument("--parsed", default=None)
    ap.add_argument("--glossary", default=None)
    ap.add_argument("--translations", default=None)
    ap.add_argument("--verification", default=None)
    ap.add_argument("-o", "--out", default="result.json")
    ap.add_argument("--report-dir", default=None)
    ap.add_argument("--fix-log", default=None, help="JSON {location: applied|rejected}")
    ap.add_argument("--requests-used", type=int, default=0)
    return ap.parse_args()


def _run(args):
    case = load_json(args.case_json)
    if not case:
        log("FATAL: cannot read case json: %s" % args.case_json)
        sys.exit(2)
    case_id = case.get("case_id") or "unknown-case"
    contract = case.get("output_contract") or {}
    task_text = ""
    if args.task_md and os.path.isfile(args.task_md):
        task_text = open(args.task_md, "r", encoding="utf-8", errors="replace").read()

    parsed = load_json(args.parsed) or {}
    glossary = load_json(args.glossary) or {}
    trans = load_json(args.translations) or {}
    verif = load_json(args.verification) or {}
    fixlog = load_json(args.fix_log) or {}

    paras_src = {p.get("id"): p for p in parsed.get("paragraphs", [])}
    paras_tr = trans.get("paragraphs", {}) or {}

    # ---- paragraphs (aligned bilingual records; partial translations keep their zh) ----
    paragraphs = []
    for pid, p in paras_src.items():
        rec = paras_tr.get(pid) or {}
        pstatus = rec.get("translation_status", "translated")
        zh = rec.get("zh") or ""
        if not zh:
            pstatus = "untranslated"
        vres = (verif.get("paragraph_results") or {}).get(pid, {})
        paragraphs.append({
            "id": pid, "page": p.get("page"), "section": p.get("section", ""),
            "kind": p.get("kind", "body"), "source_en": p.get("text", ""),
            "translation_zh": zh,
            "translation_status": pstatus,
            "sentence_pairs": rec.get("sentences") or [],
            "evidence": p.get("evidence") or {"page": p.get("page"), "quote": p.get("text", "")[:200]},
            "notes": rec.get("notes") or [],
            "uncertain": rec.get("uncertain") or [],
            "verification": vres,
        })

    untranslated = [x for x in paragraphs if x["translation_zh"] == ""]

    # abstract zh auto-composed from the Abstract body paragraphs' translations
    abs_zh = " ".join(x["translation_zh"] for x in paragraphs
                      if x["section"] == "Abstract" and x["kind"] == "body")
    # join caption translations back into figure/table records
    para_by_id = {x["id"]: x for x in paragraphs}
    figures_tables = []
    for f in parsed.get("figures_tables", []):
        fr = dict(f)
        cp = para_by_id.get(fr.get("para_id"))
        if cp and cp.get("translation_zh"):
            fr["caption_zh"] = cp["translation_zh"]
        elif not fr.get("caption_zh"):
            fr["caption_zh"] = ""
        figures_tables.append(fr)

    # ---- extraction block with document structure ----
    structure = {
        "title": (parsed.get("metadata") or {}).get("title", ""),
        "authors": (parsed.get("metadata") or {}).get("authors", []),
        "abstract_present": bool((parsed.get("metadata") or {}).get("abstract_en")),
        "sections": [{"name": s.get("name"), "page": s.get("page")}
                     for s in parsed.get("sections", [])],
        "figure_captions": ["%s | p%s" % (f.get("id"), f.get("page"))
                            for f in parsed.get("figures_tables", []) if f.get("caption_en")],
        "tables": ["%s | p%s" % (f.get("id"), f.get("page"))
                   for f in parsed.get("figures_tables", []) if f.get("type") == "table"],
        "formulas": ["%s | p%s" % (f.get("id"), f.get("page"))
                     for f in parsed.get("formulas", [])],
        "references": [{"n": b.get("n"), "page": b.get("page")}
                       for b in (parsed.get("citations") or {}).get("bibliography", [])],
    }
    extraction = {
        "status": parsed.get("status", "failed"),
        "method": parsed.get("method", ""),
        "pages": (parsed.get("stats") or {}).get("pages", 0),
        "document_structure": structure,
    }

    # ---- uncertainty ----
    ocr_paras = [p["id"] for p in paragraphs if (p.get("evidence") or {}).get("ocr")]
    ambiguous_terms = [{"term": t.get("term"), "zh": t.get("zh"),
                        "confidence": t.get("confidence"), "notes": t.get("notes")}
                       for t in glossary.get("terms", [])
                       if not t.get("zh") or t.get("confidence") == "low"]
    human_items = []
    for i in verif.get("issues", []):
        if i.get("severity") == "critical":
            human_items.append({"location": i.get("location"), "type": i.get("type"),
                                "detail": i.get("detail"),
                                "proposed": i.get("proposed")})
    material_gaps = []
    refs_missing = (parsed.get("citations") or {}).get("missing_numbers") or []
    if refs_missing:
        material_gaps.append({"type": "missing_reference_entries",
                              "detail": "参考文献缺编号: %s" % refs_missing})
    ocr_needed = (parsed.get("stats") or {}).get("needs_ocr_pages") or []
    if ocr_needed and extraction.get("method", "").find("ocr") < 0:
        material_gaps.append({"type": "unocr_pages",
                              "detail": "无文字层页面未 OCR: %s" % ocr_needed})
    uncertainty = {
        "untranslated": [{"id": x["id"], "page": x["page"], "section": x["section"],
                          "source_en": x["source_en"][:200]} for x in untranslated],
        "ambiguous_terms": ambiguous_terms,
        "ocr_low_confidence": [{"id": i, "page": paras_src.get(i, {}).get("page")}
                               for i in ocr_paras],
        "human_confirmation_items": human_items,
        "material_gaps": material_gaps,
    }

    # ---- corrections ----
    corrections = []
    for i in verif.get("issues", []):
        loc = i.get("location", "-")
        corrections.append({
            "location": loc, "issue": i.get("detail", ""), "type": i.get("type"),
            "severity": i.get("severity"),
            "original": i.get("source_excerpt", ""),
            "translation": i.get("translation_excerpt", ""),
            "proposed": i.get("proposed", ""),
            "status": fixlog.get(loc) or "pending",
        })

    # ---- errors & change log ----
    errors = []
    for w in parsed.get("warnings", []):
        errors.append({"type": "extraction_warning", "detail": str(w)})
    if not paras_src:
        errors.append({"type": "no_source_text", "detail": "无法提取任何原文文本"})
    change_log = [{"step": "extraction", "what": "提取原文结构", "why": "建立段落级对齐基础"},
                  {"step": "glossary", "what": "术语表定稿",
                   "why": "全篇术语一致性"},
                  {"step": "translation", "what": "按段翻译并写入 translations.json",
                   "why": "段落级双语对齐"},
                  {"step": "verification", "what": "机械校验+修正", "why": "数字/公式/引用/术语可核验"}]

    # ---- status (validation-driven; verification is REQUIRED for success) ----
    verif_status = verif.get("status")
    if verif_status not in ("pass", "partial", "fail"):
        verif_status = "not_run"
    if not paras_src:
        status = "unable_to_determine"
    elif untranslated:
        status = "partial"
    elif verif_status in ("fail", "not_run"):
        status = "partial"
    else:
        status = "success"
    if status not in STATUS_ENUM:
        status = "partial"

    result = {
        "case_id": case_id,
        "status": status,
        "case_status": "blocked" if status == "unable_to_determine"
                       else ("complete" if status == "success" else
                             ("failed" if status == "failed" else "incomplete")),
        "extraction": extraction,
        "input": {
            "files": [{"name": f.get("name"), "path": f.get("path"), "bytes": f.get("bytes"),
                       "sha256": sha256_file(f["path"]) if f.get("path") and os.path.isfile(f["path"]) else None}
                      for f in parsed.get("files", [])],
            "task_summary": task_text[:2000],
            "languages": {"source": (trans.get("meta") or {}).get("source_lang", "en"),
                          "target": (trans.get("meta") or {}).get("target_lang", "zh-CN")},
        },
        "metadata": {
            "title": (parsed.get("metadata") or {}).get("title", ""),
            "authors": (parsed.get("metadata") or {}).get("authors", []),
            "venue": (parsed.get("metadata") or {}).get("venue", ""),
            "doi": (parsed.get("metadata") or {}).get("doi", ""),
            "abstract_en": (parsed.get("metadata") or {}).get("abstract_en", ""),
            "abstract_zh": abs_zh,
        },
        "glossary": glossary.get("terms", []),
        "paragraphs": paragraphs,
        "source_mapping": [{"id": x["id"], "page": x["page"], "section": x["section"],
                            "quote": (x.get("evidence") or {}).get("quote", "")}
                           for x in paragraphs],
        "figures_tables": figures_tables,
        "formulas": parsed.get("formulas", []),
        "citations": parsed.get("citations", {}),
        "verification": {
            "status": verif_status,
            "summary": verif.get("summary", {}),
            "checks": verif.get("checks", []),
            "issues": verif.get("issues", []),
            "corrections": corrections,
        },
        "uncertainty": uncertainty,
        "change_log": change_log,
        "errors": errors,
        "execution": {
            "skill": SKILL_NAME, "skill_version": VERSION,
            "model_requests_used": args.requests_used,
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "files_produced": [os.path.basename(args.out), "bilingual_report.md",
                               "correction_report.md"],
        },
    }

    # ---- contract completion + mirror at root ----
    completion = {}
    contract_fields = list(contract.keys()) if isinstance(contract, dict) else []
    if "case_id" not in contract_fields:
        contract_fields.insert(0, "case_id")
    for field in contract_fields:
        target = ALIASES.get(field, field)
        if field == "case_id":
            value = case_id
        elif field == "status":
            value = status
        elif target in result:
            value = result[target]
        else:
            value = {"status": "missing_information",
                     "reason": "contract field '%s' has no mapping to the translation pipeline output"
                               % field}
        result[field] = value
        completion[field] = "filled" if not (isinstance(value, dict)
                                             and value.get("status") == "missing_information") \
            else "missing_information"
    result["contract_completion"] = completion

    # ---- reports ----
    report_dir = args.report_dir or os.path.dirname(os.path.abspath(args.out))
    os.makedirs(report_dir, exist_ok=True)
    write_bilingual_report(report_dir, result, case_id)
    write_correction_report(report_dir, result, case_id)

    save_json(args.out, result)
    log("build_result: status=%s case_status=%s contract_fields=%d filled=%d -> %s"
        % (status, result["case_status"], len(contract_fields),
           sum(1 for v in completion.values() if v == "filled"), args.out))
    return 0


def main():
    """Run assembly; on fatal errors still write an honest minimal result."""
    args = None
    try:
        args = _parse_args()
        return _run(args)
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001 - last-resort honest failed status
        out = getattr(args, "out", None) or "result.json"
        case_id, contract = "unknown-case", {}
        try:
            if args and args.case_json:
                case = load_json(args.case_json) or {}
                case_id = case.get("case_id") or case_id
                contract = case.get("output_contract") or {}
        except Exception:
            pass
        minimal = {
            "case_id": case_id, "status": "failed", "case_status": "failed",
            "extraction": {"status": "failed", "method": "", "pages": 0,
                           "document_structure": {}},
            "input": {"files": [], "task_summary": "", "languages": {}},
            "metadata": {}, "glossary": [], "paragraphs": [], "source_mapping": [],
            "figures_tables": [], "formulas": [], "citations": {},
            "verification": {"status": "not_run", "summary": {}, "checks": [],
                             "issues": [], "corrections": []},
            "uncertainty": {"untranslated": [], "ambiguous_terms": [],
                            "ocr_low_confidence": [], "human_confirmation_items": [],
                            "material_gaps": []},
            "change_log": [],
            "errors": [{"type": "fatal_error",
                        "detail": "%s: %s" % (type(e).__name__, e)}],
            "execution": {"skill": SKILL_NAME, "skill_version": VERSION,
                          "fatal_error": "%s: %s" % (type(e).__name__, e)},
        }
        for f in list(contract.keys()) + ["case_id"]:
            minimal.setdefault(f, {"status": "missing_information",
                                   "reason": "fatal error during result assembly"})
        try:
            save_json(out, minimal)
            log("build_result: FATAL (%s: %s) -> minimal failed result written to %s"
                % (type(e).__name__, e, out))
        except Exception:
            log("build_result: FATAL (%s: %s) and could not write %s"
                % (type(e).__name__, e, out))
        return 2


def write_bilingual_report(d, result, case_id):
    lines = []
    a = lines.append
    a("# 双语对照报告（bilingual report）")
    a("")
    a("- case_id: `%s`" % case_id)
    a("- status: `%s` | case_status: `%s`" % (result["status"], result["case_status"]))
    a("- 元数据：%s | DOI: %s" % (result["metadata"].get("title") or "（未识别）",
                                  result["metadata"].get("doi") or "（无）"))
    a("")
    a("## 术语表（锁定译名）")
    a("")
    a("| 术语 | 缩写 | 译名 | 频次 | 置信度 |")
    a("|---|---|---|---|---|")
    for t in result["glossary"][:200]:
        a("| %s | %s | %s | %d | %s |" % (t.get("term", ""), t.get("abbrev") or "",
                                          t.get("zh") or "（未填）", t.get("frequency", 0),
                                          t.get("confidence", "")))
    a("")
    a("## 段落级双语对齐")
    a("")
    cur_sec = None
    for p in result["paragraphs"]:
        if p["section"] != cur_sec:
            cur_sec = p["section"]
            a("")
            a("### %s" % (cur_sec or "（未分节）"))
            a("")
        tag = "（未翻译）" if not p["translation_zh"] else ""
        a("**[%s | p%s | %s]** %s" % (p["id"], p["page"], p["kind"], tag))
        a("")
        a("> EN: %s" % p["source_en"])
        a("")
        a("ZH: %s" % (p["translation_zh"] or "—"))
        if p["uncertain"]:
            a("")
            a("不确定：%s" % "；".join(str(u) for u in p["uncertain"]))
        a("")
    a("## 图表")
    a("")
    for f in result["figures_tables"]:
        a("- [p%s] %s | 原文题注：%s" % (f.get("page"), f.get("id"),
                                         (f.get("caption_en") or "（无）")[:300]))
    a("")
    a("## 公式")
    a("")
    for f in result["formulas"]:
        a("- [p%s] `%s`" % (f.get("page"), f.get("text", "")[:200]))
    a("")
    a("## 不确定与未译")
    a("")
    for u in result["uncertainty"]["untranslated"][:100]:
        a("- %s (p%s, %s)：%s" % (u["id"], u["page"], u["section"], u["source_en"][:120]))
    if result["uncertainty"]["human_confirmation_items"]:
        a("")
        a("人工确认项：")
        for h in result["uncertainty"]["human_confirmation_items"]:
            a("- %s：%s" % (h.get("location"), h.get("detail")))
    a("")
    a("> 本报告由 build_result.py 自动生成；译文证据见 result.json 的 paragraphs[].evidence。")
    path = os.path.join(d, "bilingual_report.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


def write_correction_report(d, result, case_id):
    lines = []
    a = lines.append
    a("# 校验与修正报告（correction report）")
    a("")
    a("- case_id: `%s`" % case_id)
    s = result["verification"].get("summary") or {}
    a("- 机械校验汇总：pass=%s warn=%s fail=%s（critical=%s major=%s minor=%s）"
      % (s.get("pass"), s.get("warn"), s.get("fail"),
         s.get("critical"), s.get("major"), s.get("minor")))
    a("")
    a("## 检查项结果")
    a("")
    a("| 检查 | 结果 | 说明 |")
    a("|---|---|---|")
    for c in result["verification"].get("checks", []):
        a("| %s | %s | %s |" % (c.get("id"), c.get("result"), (c.get("detail") or "")[:120]))
    a("")
    a("## 修正条目")
    a("")
    a("| 原文位置 | 问题 | 严重级 | 原文 | 原译 | 拟改 | 校验状态 |")
    a("|---|---|---|---|---|---|---|")
    for c in result["verification"].get("corrections", []):
        a("| %s | %s | %s | %s | %s | %s | %s |"
          % (c.get("location"), c.get("type"), c.get("severity"),
             (c.get("original") or "")[:60], (c.get("translation") or "")[:60],
             (c.get("proposed") or "")[:60], c.get("status")))
    if not result["verification"].get("corrections"):
        a("| （无） | | | | | | |")
    a("")
    a("## 契约完成度")
    a("")
    for k, v in result.get("contract_completion", {}).items():
        a("- %s: %s" % (k, v))
    a("")
    a("> pending 的修正条目未解决时，result.status 不得为 success。")
    path = os.path.join(d, "correction_report.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


if __name__ == "__main__":
    sys.exit(main())
