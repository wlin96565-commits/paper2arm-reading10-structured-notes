"""verify_translation.py - deterministic bilingual verification (zero model cost).

Compares parsed.json (source), glossary.json (locked terms) and translations.json
(agent output) and emits verification.json with per-check pass/warn/fail results,
issue records (location/type/severity/excerpts/proposed fix) and a validation-
driven overall status. The agent re-runs this script after every fix round.

Usage:
    python verify_translation.py parsed.json glossary.json translations.json -o verification.json
"""
import argparse
import collections
import re
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (load_json, save_json, log, scientific_tokens, ref_numbers,  # noqa: E402
                    cue_counts, norm_ws, strip_ws)

UNCERTAIN_RE = re.compile(r"【待核|［待核|\[待核|【原文|（原文|\(原文|【不确定|待人工确认|【待查")

_SENT_SPLIT = re.compile(r"(?<=[.!?;])\s+(?=[A-Z0-9(])")
_ABBR_END = re.compile(
    r"(?<![A-Za-z/])(?:[A-Z]\.|[A-Z][a-z]{0,2}\.|et al\.|e\.g|i\.e|vs\.|Fig\.|eq\.)\s*$")


def split_sentences(text):
    """Sentence split that does not break after initials/abbreviations (J. A. Smith, et al.)."""
    parts = _SENT_SPLIT.split((text or "").strip())
    out, buf = [], ""
    for part in parts:
        buf = (buf + " " + part) if buf else part
        if _ABBR_END.search(buf):
            continue
        out.append(buf)
        buf = ""
    if buf.strip():
        out.append(buf)
    return [s.strip() for s in out if s.strip()]


def excerpt(s, n=80):
    s = norm_ws(s or "")
    return s if len(s) <= n else s[:n] + "…"


def issue(location, itype, severity, src, tr, detail, proposed):
    return {"location": location, "type": itype, "severity": severity,
            "source_excerpt": excerpt(src), "translation_excerpt": excerpt(tr),
            "detail": detail, "proposed": proposed}


def multiset_counts(items):
    return collections.Counter(items)


def main():
    ap = argparse.ArgumentParser(description="Deterministic translation verification")
    ap.add_argument("parsed", help="parsed.json")
    ap.add_argument("glossary", help="glossary.json with locked zh")
    ap.add_argument("translations", help="translations.json (agent output)")
    ap.add_argument("-o", "--out", default="verification.json")
    args = ap.parse_args()

    parsed = load_json(args.parsed)
    glossary = load_json(args.glossary)
    trans = load_json(args.translations)
    if not parsed or not trans:
        log("FATAL: cannot read parsed/glossary/translations")
        sys.exit(2)

    paras_src = {p["id"]: p for p in parsed.get("paragraphs", []) if p.get("text")}
    paras_tr = trans.get("paragraphs", {}) or {}
    checks = []
    issues = []
    para_results = {}

    # ---- V1 paragraph completeness & order ----
    src_ids = list(paras_src.keys())
    tr_ids = list(paras_tr.keys())
    missing = [i for i in src_ids if i not in tr_ids]
    extra = [i for i in tr_ids if i not in src_ids]
    order_ok = True
    seq = [i for i in src_ids if i in tr_ids]
    if seq != sorted(seq):
        order_ok = False
    v1_issues = []
    for i in missing:
        v1_issues.append(issue(i, "paragraph_missing", "critical",
                               paras_src[i]["text"], "", "源段落无译文", "补译该段"))
    for i in extra:
        v1_issues.append(issue(i, "paragraph_extra", "warn", "", paras_tr[i].get("zh", ""),
                               "译文中出现源文档没有的段落 ID", "删除或核对 ID"))
    if not order_ok:
        v1_issues.append(issue("-", "paragraph_order", "critical", "", "",
                               "译文段落顺序与源文档不一致", "按源文档顺序重排"))
    checks.append({"id": "V1_para_completeness", "result": "fail" if v1_issues else "pass",
                   "detail": "src=%d tr=%d missing=%d extra=%d order_ok=%s"
                             % (len(src_ids), len(tr_ids), len(missing), len(extra), order_ok),
                   "issues": v1_issues})
    issues.extend(v1_issues)

    # ---- V2-V10 per paragraph ----
    glossary_terms = glossary.get("terms", []) if glossary else []
    unfilled_terms = [t["term"] for t in glossary_terms if not t.get("zh")]
    if unfilled_terms:
        checks.append({"id": "V0_glossary_filled", "result": "warn",
                       "detail": "术语表有 %d 条未填 zh，先定稿再翻译正文" % len(unfilled_terms),
                       "issues": []})

    zh_len_anomaly, cue_warns, uncertain_hits = 0, 0, collections.Counter()

    for pid in src_ids:
        src = paras_src[pid]["text"] or ""
        rec = paras_tr.get(pid)
        presult = {"status": "ok", "issues": []}
        if not rec:
            presult["status"] = "untranslated"
            presult["issues"] = ["paragraph_missing"]
            issues.append(issue(pid, "paragraph_empty", "critical", src, "",
                                "该段译文记录为空（{}），却未标 untranslated",
                                "补译该段，或标 translation_status=untranslated 并留空 zh"))
            para_results[pid] = presult
            continue
        zh = rec.get("zh") or ""
        st = rec.get("translation_status", "translated")
        if st != "translated" and not zh:
            para_results[pid] = {"status": "untranslated", "issues": ["untranslated"]}
            continue

        s_tok = scientific_tokens(src)
        t_tok = scientific_tokens(zh)

        # V2 numbers
        s_nums = multiset_counts(s_tok["numbers"])
        t_nums = multiset_counts(t_tok["numbers"])
        for n, c in s_nums.items():
            if t_nums.get(n, 0) < c:
                presult["issues"].append("number_missing")
                issues.append(issue(pid, "number_missing", "critical", src, zh,
                                    "数字 %s 出现 %d 次，译文缺失" % (n, c),
                                    "补译数字 %s（保持原值）" % n))
            elif t_nums.get(n, 0) > c:
                presult["issues"].append("number_extra")
                issues.append(issue(pid, "number_extra", "warn", src, zh,
                                    "数字 %s 在译文中多出 %d 次" % (n, t_nums[n] - c),
                                    "核对是否为新增数据"))
        for n in t_nums:
            if s_nums.get(n, 0) == 0:
                presult["issues"].append("number_extra")
                issues.append(issue(pid, "number_extra", "warn", src, zh,
                                    "译文出现原文没有的数字 %s" % n, "删除或标注来源"))

        # V3 units
        s_units = multiset_counts(s_tok["units"])
        t_units = multiset_counts(t_tok["units"])
        for u, c in s_units.items():
            if t_units.get(u, 0) < c:
                presult["issues"].append("unit_missing")
                issues.append(issue(pid, "unit_missing", "critical", src, zh,
                                    "单位 %s 出现 %d 次，译文缺失" % (u, c),
                                    "保留原单位符号 %s" % u))

        # V4 formulas
        for f in s_tok["formulas"]:
            if strip_ws(f) not in strip_ws(zh):
                presult["issues"].append("formula_missing")
                issues.append(issue(pid, "formula_missing", "critical", src, zh,
                                    "公式/记号片段「%s」未在译文中逐字保留" % f,
                                    "在译文中原样保留该公式片段"))

        # V5 citations
        s_cits = multiset_counts(s_tok["citations"])
        t_cits = multiset_counts(t_tok["citations"])
        for c, n in s_cits.items():
            if t_cits.get(c, 0) < n:
                presult["issues"].append("citation_missing")
                issues.append(issue(pid, "citation_missing", "critical", src, zh,
                                    "引用标记 %s 缺失" % c, "保留原引用标记 %s" % c))

        # V6 fig/table references (number set comparison)
        s_refs = ref_numbers(s_tok["figrefs"] + s_tok["tablerefs"])
        t_refs = set()
        for m in t_tok["figtab_nums_zh"]:
            t_refs.update(int(n) for n in re.findall(r"\d+", m))
        for n in s_refs:
            if n not in t_refs:
                presult["issues"].append("figref_missing")
                issues.append(issue(pid, "figref_missing", "major", src, zh,
                                    "图/表编号 %d 未在译文中出现" % n,
                                    "保留「图 %d/表 %d」引用" % (n, n)))

        # V8 cue soft-check (source has cue but translation lacks it)
        s_cues = cue_counts(src, "en")
        t_cues = cue_counts(zh, "zh")
        for kind in ("neg", "cond", "causal", "concess"):
            if s_cues.get(kind, 0) > 0 and t_cues.get(kind, 0) == 0:
                cue_warns += 1
                presult["issues"].append("cue_missing_%s" % kind)
                issues.append(issue(pid, "cue_missing", "minor", src, zh,
                                    "原文含%s关系提示词，译文未见对应表达，请复核语义" % kind,
                                    "按 translation-guidelines 补%s关系词" % kind))

        # V9 length anomaly (skip very short sources; direction-aware bounds:
        # Chinese is ~1/3 the length of English, so zh targets get wider bounds)
        if zh and src and len(src) >= 40 and paras_src[pid].get("kind") == "body":
            target_lang = ((trans.get("meta") or {}).get("target_lang") or "zh-CN")
            lo, hi = (0.25, 2.5) if target_lang.lower().startswith("zh") else (0.4, 3.5)
            ratio = len(zh) / max(1, len(src))
            if ratio < lo or ratio > hi:
                zh_len_anomaly += 1
                presult["issues"].append("length_anomaly")
                issues.append(issue(pid, "length_anomaly", "minor", src, zh,
                                    "译文/原文字符比 %.2f（%s 目标区间 %.2f-%.2f），疑似漏译或增译"
                                    % (ratio, target_lang, lo, hi),
                                    "逐句核对，删除增译或补全漏译"))

        # V10 uncertainty markers
        for m in UNCERTAIN_RE.findall(zh):
            uncertain_hits[m] += 1

        # V11 sentence-level alignment (soft check; body paragraphs only)
        s_pairs = rec.get("sentences") or []
        n_src_sent = max(1, len(split_sentences(src)))
        if paras_src[pid].get("kind") != "body":
            pass
        elif not s_pairs:
            presult["issues"].append("sentence_alignment_missing")
            issues.append(issue(pid, "sentence_alignment", "minor", src, zh,
                                "未提供句级对齐 sentences[]",
                                "按模板补 sentences[] 句对（原句↔译句）"))
        elif abs(len(s_pairs) - n_src_sent) > max(2, int(0.3 * n_src_sent)):
            presult["issues"].append("sentence_alignment_mismatch")
            issues.append(issue(pid, "sentence_alignment", "minor", src, zh,
                                "句对数 %d 与源句数 %d 偏差过大，疑似漏句/并句"
                                % (len(s_pairs), n_src_sent),
                                "核对句子切分，补齐或合并句对"))

        # V12 translation basis notes (soft check; body paragraphs only)
        if paras_src[pid].get("kind") == "body" and zh and not (rec.get("notes") or []):
            presult["issues"].append("translation_basis_missing")
            issues.append(issue(pid, "translation_basis", "minor", src, zh,
                                "未提供译法依据 notes[]（术语执行/公式与数字保留/代词消歧依据）",
                                "补一条译法依据 note"))

        para_results[pid] = presult
        if presult["issues"]:
            para_results[pid]["status"] = "flagged"

    checks.append({"id": "V2_numbers", "result": "fail" if any(
        i["type"] == "number_missing" for i in issues) else ("warn" if any(
        i["type"] == "number_extra" for i in issues) else "pass"),
        "detail": "数字缺失=%d 数字多出=%d" % (
            sum(1 for i in issues if i["type"] == "number_missing"),
            sum(1 for i in issues if i["type"] == "number_extra")), "issues": []})
    checks.append({"id": "V3_units", "result": "fail" if any(
        i["type"] == "unit_missing" for i in issues) else "pass",
        "detail": "单位缺失=%d" % sum(1 for i in issues if i["type"] == "unit_missing"),
        "issues": []})
    checks.append({"id": "V4_formulas", "result": "fail" if any(
        i["type"] == "formula_missing" for i in issues) else "pass",
        "detail": "公式缺失=%d" % sum(1 for i in issues if i["type"] == "formula_missing"),
        "issues": []})
    checks.append({"id": "V5_citations", "result": "fail" if any(
        i["type"] == "citation_missing" for i in issues) else "pass",
        "detail": "引用缺失=%d" % sum(1 for i in issues if i["type"] == "citation_missing"),
        "issues": []})
    checks.append({"id": "V6_figrefs", "result": "fail" if any(
        i["type"] == "figref_missing" for i in issues) else "pass",
        "detail": "图/表引用缺失=%d" % sum(1 for i in issues if i["type"] == "figref_missing"),
        "issues": []})
    checks.append({"id": "V8_cues", "result": "warn" if cue_warns else "pass",
                   "detail": "提示词疑似缺失=%d（软校验，需语义复核）" % cue_warns, "issues": []})
    checks.append({"id": "V9_length", "result": "warn" if zh_len_anomaly else "pass",
                   "detail": "长度异常段落=%d" % zh_len_anomaly, "issues": []})
    checks.append({"id": "V10_uncertain", "result": "pass",
                   "detail": "收集到不确定标记 %d 类：%s" % (
                       len(uncertain_hits), dict(uncertain_hits) or "无"), "issues": []})
    n_sent_issues = sum(1 for i in issues if i["type"] == "sentence_alignment")
    checks.append({"id": "V11_sentences", "result": "warn" if n_sent_issues else "pass",
                   "detail": "句级对齐问题=%d（软校验）" % n_sent_issues, "issues": []})
    n_basis = sum(1 for i in issues if i["type"] == "translation_basis")
    checks.append({"id": "V12_basis_notes", "result": "warn" if n_basis else "pass",
                   "detail": "缺译法依据的段落=%d（软校验）" % n_basis, "issues": []})

    # ---- V7 glossary consistency ----
    v7_issues = []
    for t in glossary_terms:
        term = t.get("term", "")
        zh_locked = t.get("zh")
        if not term or not zh_locked:
            continue
        variants = [term] + list(t.get("variants") or [])
        for pid in t.get("sources", []):
            src = paras_src.get(pid, {}).get("text", "") or ""
            rec = paras_tr.get(pid, {})
            zh = rec.get("zh", "") if rec else ""
            if rec and rec.get("translation_status") != "translated":
                continue
            appears = any(_boundary(src, v) for v in variants)
            if not appears:
                continue
            if zh_locked == term or zh_locked in (t.get("abbrev") or ""):
                ok = any(_boundary(zh, v) for v in variants) or zh_locked in zh
            else:
                ok = zh_locked in zh
            if not ok:
                v7_issues.append(issue(pid, "term_missing_in_translation", "major", src, zh,
                                       "术语 %s（锁定译名「%s」）在该段译文中未使用" % (term, zh_locked),
                                       "改用锁定译名「%s」或显式加 uncertain 说明" % zh_locked))
    checks.append({"id": "V7_terminology", "result": "fail" if v7_issues else "pass",
                   "detail": "术语不一致=%d" % len(v7_issues), "issues": v7_issues})
    issues.extend(v7_issues)

    # ---- summary & status ----
    n_pass = sum(1 for c in checks if c["result"] == "pass")
    n_warn = sum(1 for c in checks if c["result"] == "warn")
    n_fail = sum(1 for c in checks if c["result"] == "fail")
    n_crit = sum(1 for i in issues if i["severity"] == "critical")
    n_major = sum(1 for i in issues if i["severity"] == "major")
    n_minor = sum(1 for i in issues if i["severity"] == "minor")
    status = "fail" if (n_fail or n_crit or n_major) else ("partial" if n_warn else "pass")

    result = {
        "status": status,
        "summary": {"pass": n_pass, "warn": n_warn, "fail": n_fail,
                    "critical": n_crit, "major": n_major, "minor": n_minor},
        "checks": checks,
        "issues": issues,
        "paragraph_results": para_results,
        "uncertain_markers": dict(uncertain_hits),
    }
    save_json(args.out, result)
    log("verify_translation: status=%s pass=%d warn=%d fail=%d (crit=%d major=%d minor=%d) -> %s"
        % (status, n_pass, n_warn, n_fail, n_crit, n_major, n_minor, args.out))
    return 1 if status == "fail" else 0


def _boundary(text, term):
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])",
                     text or "", re.I) is not None


if __name__ == "__main__":
    sys.exit(main())
