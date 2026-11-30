"""selftest.py - end-to-end local self-test of the translation pipeline.

Runs the complete chain on the bundled illustrative example (examples/) and on
generated minimal/garbage PDFs. Uses REALISTIC Chinese fixture translations so
number/unit/citation/figure-reference regexes are exercised against actual
Chinese text, verifies that the deterministic checks catch injected errors
(a corrupted number, a dropped citation, a replaced term, missing sentence
pairs), tests the honest failure path (unreadable PDF -> unable_to_determine),
validates result.json against the output contract, and audits the skill tree
against the platform packaging limits (<=50 UTF-8 text files, <=500KB each,
<=2MB total, no symlinks). Exit 0 = all checks pass. No third-party deps.

Usage: python tests/selftest.py
"""
import json
import os
import re
import sys
import tempfile
import zlib

sys.dont_write_bytecode = True  # keep the skill tree free of __pycache__
try:  # avoid UnicodeEncodeError on GBK consoles (cp936) when printing test names
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(SKILL, "scripts")
sys.path.insert(0, SCRIPTS)

import importlib.util  # noqa: E402
from verify_translation import split_sentences  # noqa: E402
from common import number_tokens, scientific_tokens  # noqa: E402
from extract_pdf import build_parsed  # noqa: E402

PASS = []
FAIL = []


def check(name, cond, detail=""):
    if cond:
        PASS.append((name, detail))
        print("PASS  %s%s" % (name, (" | " + detail) if detail else ""))
    else:
        FAIL.append((name, detail))
        print("FAIL  %s%s" % (name, (" | " + detail) if detail else ""))


def run_module(name, argv):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sys.argv = [name + ".py"] + argv
    return mod.main()


def load(p):
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def save(p, obj):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


# Realistic Chinese translations of examples/paper.example.txt (test fixture
# only; numbers/units/formulas/citations/figure refs preserved, locked terms used).
ZH_FIXTURE = {
    "Mechanistic Modeling": "细胞转运的机制建模",
    "John A. Smith": "John A. Smith，Li Wei",
    "Abstract": "摘要",
    "Cellular transport is not":
        "细胞转运并不是一个已被完全理解的过程。本文提出一种卷积神经网络"
        "（convolutional neural network, CNN）模型，以 95.2% 的准确率预测转运速率，"
        "平均误差低于 0.05 mg/L。由于现有模型未能刻画非线性效应，本方法将误差降低了 12.5%。"
        "尽管模型结构简单，每个样本的延迟仅为 3 ms。结果见图 2 和表 1 [1]。",
    "1. Introduction": "1. 引言",
    "Cellular transport plays":
        "细胞转运在药物递送中发挥核心作用。然而，现有模型无法解释所观察到的 2.3 倍的"
        "渗透性增加。如果膜电位超过 40 mV，通道打开，否则保持关闭。"
        "这表明电压而非浓度单独控制着转运。",
    "2. Methods": "2. 方法",
    "We measured":
        "我们在 310 K 和 101.3 kPa 下测量了转运速率。能量由 E = mc^2 (1) 给出，"
        "其中 m 为质量。样品稀释至 1.5e-3 mol/L 并用色谱进行分析。"
        "标准差为 0.02（n=120），95% 置信区间为 1.2-3.4。",
    "3. Results": "3. 结果与讨论",
    "The CNN model":
        "CNN 模型达到了 95.2% 的准确率，与我们的预测一致。因此，该模型使误差降低 12.5%。"
        "尽管数据集较小，未观察到过拟合。这些结果表明转运依赖于电压，而非浓度。",
    "References": "参考文献",
    "[1] Smith": "[1] Smith J, Wei L. Mechanistic modeling of cellular transport. "
                  "J. Model. 2024;12(3):45-52.",
}


def build_real_translations(parsed, glossary, tamper=False):
    """Realistic Chinese translations with sentence pairs (test fixture only)."""
    paras = {}
    aligned = True
    for p in parsed["paragraphs"]:
        src = p["text"]
        key = next((k for k in ZH_FIXTURE if src.startswith(k)), None)
        zh = ZH_FIXTURE[key] if key else src
        # glossary completeness: append locked zh that do not appear naturally
        # (insert before the trailing punctuation so sentence counts stay aligned)
        missing = [t["zh"] for t in glossary["terms"]
                   if p["id"] in t.get("sources", []) and t.get("zh")
                   and t["zh"] not in zh]
        if missing:
            suffix = "（术语：" + " ".join(missing) + "）"
            if zh and zh[-1] in "。！？；":
                zh = zh[:-1] + suffix + zh[-1]
            else:
                zh = zh + suffix
        src_sents = split_sentences(src)
        zh_sents = [s for s in re.split(r"(?<=[。！？；])", zh) if s.strip()]
        pairs = []
        if p["kind"] == "body":
            if len(src_sents) == len(zh_sents):
                pairs = [{"en": a, "zh": b} for a, b in zip(src_sents, zh_sents)]
            else:
                aligned = False
        else:
            pairs = [{"en": src, "zh": zh}]
        notes = ["selftest fixture"]
        if tamper and p["kind"] == "body":
            zh = re.sub(r"0\.05", "0.5", zh)
            zh = re.sub(r"12\.5", "12.6", zh)
            zh = re.sub(r"\[\d+\]", "", zh)
            zh = zh.replace("卷积神经网络", "神经网络")
            pairs = []
            notes = []  # V12: missing translation-basis notes must be caught
        paras[p["id"]] = {"zh": zh, "sentences": pairs, "notes": notes, "uncertain": [],
                          "translation_status": "translated"}
    return {"meta": {"source_lang": "en", "target_lang": "zh-CN",
                     "glossary_locked": True, "notes": ["selftest fixture"]},
            "paragraphs": paras}, aligned


def build_minimal_pdf(lines, path):
    def esc(s):
        return s.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
    content = b"BT /F1 12 Tf 50 720 Td 14 TL\n" + \
        b"\n".join(("(%s) Tj T*" % esc(l)).encode("latin-1") for l in lines) + b"\nET"
    comp = zlib.compress(content)
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(comp) + comp + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n" % (len(objs) + 1)
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objs) + 1, xref)
    with open(path, "wb") as f:
        f.write(bytes(out))


def tree_audit(root):
    n, total, problems = 0, 0, []
    for dirpath, dirnames, filenames in os.walk(root):
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            if os.path.islink(p):
                problems.append("symlink: %s" % p)
                continue
            size = os.path.getsize(p)
            n += 1
            total += size
            if size > 500 * 1024:
                problems.append(">500KB: %s (%d)" % (p, size))
            try:
                with open(p, "r", encoding="utf-8") as f:
                    f.read(200)
            except UnicodeDecodeError:
                problems.append("non-UTF8-text: %s" % p)
            if fn.endswith((".pyc", ".log", ".pdf", ".zip")):
                problems.append("forbidden type: %s" % p)
    if n > 50:
        problems.append("file count %d > 50" % n)
    if total > 2 * 1024 * 1024:
        problems.append("total size %d > 2MB" % total)
    return n, total, problems


def main():
    print("== scientific-literature-translation selftest ==")
    tmp = tempfile.mkdtemp(prefix="skill_selftest_")
    ex = os.path.join(SKILL, "examples")
    case = os.path.join(ex, "input.example.json")
    paper_txt = os.path.join(ex, "paper.example.txt")
    paper_pdf = os.path.join(tmp, "fixture.pdf")
    work = os.path.join(tmp, "work")
    outdir = os.path.join(tmp, "output")
    os.makedirs(work)
    os.makedirs(outdir)
    parsed_p = os.path.join(work, "parsed.json")
    glossary_p = os.path.join(work, "glossary.json")
    trans_p = os.path.join(work, "translations.json")
    verif_p = os.path.join(work, "verification.json")
    result_p = os.path.join(outdir, "result.json")

    # 0) number canonicalization unit checks (scientific notation must not be mangled)
    check("canon: 1.5×10^-3", [n for n, _ in number_tokens("1.5×10^-3 mol/L")] == ["0.0015"],
          str(number_tokens("1.5×10^-3 mol/L")))
    check("canon: 1.5×10⁻³", [n for n, _ in number_tokens("1.5×10⁻³ mol/L")] == ["0.0015"],
          str(number_tokens("1.5×10⁻³ mol/L")))
    check("canon: 2.5×10^6", [n for n, _ in number_tokens("2.5×10^6")] == ["2.5e+06"],
          str(number_tokens("2.5×10^6")))
    check("canon: e-3 == ×10⁻³",
          [n for n, _ in number_tokens("1.5e-3")] == [n for n, _ in number_tokens("1.5×10⁻³")])
    check("canon: bare superscript 10⁻⁵",
          [n for n, _ in number_tokens("10⁻⁵")] == ["0.0001"],
          str(number_tokens("10⁻⁵")))
    check("canon: full-width citation ［12］",
          scientific_tokens("见文献［12］。")["citations"] == ["［12］"],
          str(scientific_tokens("见文献［12］。")["citations"]))

    # 1) plaintext extraction
    rc = run_module("extract_pdf", [paper_txt, "-o", parsed_p])
    check("extract_pdf(plaintext) rc=0", rc == 0)
    parsed = load(parsed_p)
    check("extract: status ok", parsed.get("status") == "ok", parsed.get("status"))
    ids = [p["id"] for p in parsed["paragraphs"]]
    check("extract: ids sorted & unique", ids == sorted(ids) and len(ids) == len(set(ids)),
          "%d paragraphs" % len(ids))
    secs = [s["name"] for s in parsed["sections"]]
    check("extract: sections found",
          any("Abstract" in s for s in secs) and any("Methods" in s for s in secs), str(secs))
    check("extract: reference parsed", len(parsed["citations"]["bibliography"]) >= 1)
    check("extract: authors split from title",
          (parsed["metadata"] or {}).get("authors") == ["John A. Smith", "Li Wei"],
          str((parsed["metadata"] or {}).get("authors")))

    # 2) minimal PDF extraction (builtin fallback layer)
    build_minimal_pdf([
        "Minimal Fixture Paper", "", "Abstract",
        "We propose a model with 95.2% accuracy and an error below 0.05 mg/L.",
        "The energy is E = mc^2 (1). Results are shown in Fig. 2 [1].",
        "1. Introduction", "Current models cannot explain this effect.",
        "References", "[1] Smith J. A minimal paper. J. Test. 2024.",
    ], paper_pdf)
    parsed_pdf_p = os.path.join(work, "parsed_pdf.json")
    rc = run_module("extract_pdf", [paper_pdf, "-o", parsed_pdf_p])
    parsed_pdf = load(parsed_pdf_p)
    check("extract_pdf(PDF) rc=0", rc == 0)
    check("extract_pdf(PDF): paragraphs found", len(parsed_pdf["paragraphs"]) >= 5,
          "method=%s paragraphs=%d" % (parsed_pdf["method"], len(parsed_pdf["paragraphs"])))

    # 2b) block dedup: short headers collapse, long repeated paragraphs never drop
    def blk(text):
        return {"lines": [{"text": text, "bbox": None, "size": 0.0, "bold": False}],
                "bbox": None, "text": text}
    pp_short = build_parsed([{"page": 1, "width": 0, "height": 0, "images": 0,
                              "blocks": [blk("Running title"), blk("Running title")]}],
                            "test", [], "x.txt")
    check("dedup: short repeated header collapsed",
          sum(1 for p in pp_short["paragraphs"] if p["text"] == "Running title") == 1)
    long_text = ("The same long paragraph appears twice and must never be dropped because "
                 "paragraph completeness is a hard requirement of the challenge.")
    pp_long = build_parsed([{"page": 1, "width": 0, "height": 0, "images": 0,
                             "blocks": [blk(long_text), blk(long_text)]}],
                           "test", [], "x.txt")
    check("dedup: long repeated paragraph kept",
          sum(1 for p in pp_long["paragraphs"] if p["text"] == long_text) == 2)

    # 3) terminology
    rc = run_module("extract_terms", [parsed_p, "-o", glossary_p])
    check("extract_terms rc=0", rc == 0)
    glossary = load(glossary_p)
    terms = {t["term"].lower(): t for t in glossary["terms"]}
    check("terms: CNN pair found",
          "convolutional neural network" in terms and terms["convolutional neural network"]["zh"]
          == "卷积神经网络")
    # agent lock step (fill remaining zh) - simulated here
    for t in glossary["terms"]:
        if not t.get("zh"):
            t["zh"] = t["term"] + "（原文）"
    save(glossary_p, glossary)

    # 4) realistic Chinese translation -> verification must pass
    good, aligned = build_real_translations(parsed, glossary, tamper=False)
    save(trans_p, good)
    check("fixture: sentence counts aligned", aligned)
    rc = run_module("verify_translation", [parsed_p, glossary_p, trans_p, "-o", verif_p])
    verif = load(verif_p)
    check("verify(good zh): status=pass", verif["status"] == "pass", verif["status"])
    check("verify(good zh): no critical/major",
          verif["summary"].get("critical", 0) == 0 and verif["summary"].get("major", 0) == 0,
          str(verif["summary"]))

    # 4b) good translation -> success path must also work
    good_result_p = os.path.join(outdir, "result_good.json")
    rc = run_module("build_result", ["--case-json", case, "--parsed", parsed_p,
                                     "--glossary", glossary_p, "--translations", trans_p,
                                     "--verification", verif_p, "-o", good_result_p,
                                     "--report-dir", outdir, "--requests-used", "6"])
    check("build(good) rc=0", rc == 0)
    good_result = load(good_result_p)
    check("build(good): status=success", good_result["status"] == "success",
          good_result["status"])
    check("build(good): abstract_zh auto-composed",
          bool(good_result["metadata"].get("abstract_zh")),
          good_result["metadata"].get("abstract_zh", "")[:60])
    rc = run_module("validate_result", [good_result_p, "--case-json", case])
    check("validate(good): rc=0", rc == 0)

    # 5) tampered translation -> checks must catch the errors
    bad, _ = build_real_translations(parsed, glossary, tamper=True)
    save(trans_p, bad)
    rc = run_module("verify_translation", [parsed_p, glossary_p, trans_p, "-o", verif_p])
    verif = load(verif_p)
    types = {i["type"] for i in verif["issues"]}
    check("verify(tampered): number_missing caught", "number_missing" in types, str(types))
    check("verify(tampered): citation_missing caught", "citation_missing" in types)
    check("verify(tampered): term_missing caught", "term_missing_in_translation" in types)
    check("verify(tampered): sentence_alignment caught", "sentence_alignment" in types)
    check("verify(tampered): translation_basis caught", "translation_basis" in types)
    check("verify(tampered): status=fail", verif["status"] == "fail", verif["status"])

    # 6) build result from tampered state -> honest partial status
    rc = run_module("build_result", ["--case-json", case, "--task-md",
                                     os.path.join(ex, "task.example.md"),
                                     "--parsed", parsed_p, "--glossary", glossary_p,
                                     "--translations", trans_p, "--verification", verif_p,
                                     "-o", result_p, "--report-dir", outdir,
                                     "--requests-used", "6"])
    check("build_result rc=0", rc == 0)
    result = load(result_p)
    check("build: case_id kept", result["case_id"] == "example-case-translation-001")
    check("build: honest partial status", result["status"] == "partial", result["status"])
    contract = load(case)["output_contract"]
    fields = list(contract.keys()) + ["case_id"]
    missing = [f for f in fields if f not in result or result[f] is None]
    check("build: all contract fields present", not missing, str(missing))
    check("build: reports written",
          os.path.isfile(os.path.join(outdir, "bilingual_report.md"))
          and os.path.isfile(os.path.join(outdir, "correction_report.md")))

    # 7) validate_result on the partial result -> structural pass
    rc = run_module("validate_result", [result_p, "--case-json", case])
    check("validate(partial): rc=0", rc == 0)

    # 8) validate_result must reject a corrupted result
    result2 = dict(result)
    result2["case_id"] = "wrong-case-id"
    bad_result_p = os.path.join(tmp, "bad_result.json")
    save(bad_result_p, result2)
    rc = run_module("validate_result", [bad_result_p, "--case-json", case])
    check("validate(case_id mismatch): rc!=0", rc != 0)

    # 8b) empty record {} must be caught as critical
    save(trans_p, good)
    empty_id = next(p["id"] for p in parsed["paragraphs"] if p["kind"] == "body")
    bad2 = json.loads(json.dumps(good))
    bad2["paragraphs"][empty_id] = {}
    save(trans_p, bad2)
    run_module("verify_translation", [parsed_p, glossary_p, trans_p, "-o", verif_p])
    verif = load(verif_p)
    types = {i["type"] for i in verif["issues"]}
    check("verify(empty record): paragraph_empty critical", "paragraph_empty" in types, str(types))
    check("verify(empty record): status=fail", verif["status"] == "fail", verif["status"])

    # 8c) success is impossible without running verification
    save(trans_p, good)
    nc_p = os.path.join(outdir, "result_noverify.json")
    run_module("build_result", ["--case-json", case, "--parsed", parsed_p,
                                "--glossary", glossary_p, "--translations", trans_p,
                                "-o", nc_p, "--report-dir", outdir, "--requests-used", "1"])
    nc = load(nc_p)
    check("build(no verification): status=partial", nc["status"] == "partial", nc["status"])
    check("build(no verification): verification=not_run",
          nc["verification"]["status"] == "not_run", nc["verification"]["status"])

    # 8d) partial translation_status keeps its zh in the deliverable
    save(trans_p, good)
    partial_rec = json.loads(json.dumps(good))
    pid_body = next(p["id"] for p in parsed["paragraphs"] if p["kind"] == "body")
    partial_rec["paragraphs"][pid_body]["translation_status"] = "partial"
    save(trans_p, partial_rec)
    run_module("verify_translation", [parsed_p, glossary_p, trans_p, "-o", verif_p])
    prec_p = os.path.join(outdir, "result_partialrec.json")
    run_module("build_result", ["--case-json", case, "--parsed", parsed_p,
                                "--glossary", glossary_p, "--translations", trans_p,
                                "--verification", verif_p, "-o", prec_p,
                                "--report-dir", outdir, "--requests-used", "3"])
    prec = load(prec_p)
    ppar = next(p for p in prec["paragraphs"] if p["id"] == pid_body)
    check("build(partial rec): zh kept", ppar["translation_status"] == "partial"
          and bool(ppar["translation_zh"]), ppar["translation_status"])

    # 8e) caption translations are joined back into figures_tables
    pc = build_parsed([{"page": 1, "width": 0, "height": 0, "images": 0,
                        "blocks": [blk("Minimal Paper"), blk("Fig. 2. Predicted rates.")]}],
                      "test", [], "x.txt")
    cap_id = next(p["id"] for p in pc["paragraphs"] if p["kind"] == "caption")
    tr_cap = {"meta": {}, "paragraphs": {
        cap_id: {"zh": "图 2. 预测速率。", "translation_status": "translated"},
        pc["paragraphs"][0]["id"]: {"zh": "最小论文", "translation_status": "translated"}}}
    save(os.path.join(work, "parsed_cap.json"), pc)
    save(os.path.join(work, "trans_cap.json"), tr_cap)
    cap_p = os.path.join(outdir, "result_cap.json")
    run_module("build_result", ["--case-json", case,
                                "--parsed", os.path.join(work, "parsed_cap.json"),
                                "--glossary", glossary_p,
                                "--translations", os.path.join(work, "trans_cap.json"),
                                "--verification", verif_p, "-o", cap_p,
                                "--report-dir", outdir, "--requests-used", "1"])
    cap_res = load(cap_p)
    check("build(caption): caption_zh joined",
          cap_res["figures_tables"][0].get("caption_zh") == "图 2. 预测速率。",
          str(cap_res["figures_tables"][0]))

    # 8f) fatal assembly error -> honest failed result instead of a crash
    badcase_p = os.path.join(tmp, "badcase.json")
    open(badcase_p, "w", encoding="utf-8").write("[1,2]")
    fatal_p = os.path.join(outdir, "result_fatal.json")
    rc = run_module("build_result", ["--case-json", badcase_p, "--parsed", parsed_p,
                                     "--glossary", glossary_p, "--translations", trans_p,
                                     "--verification", verif_p, "-o", fatal_p,
                                     "--report-dir", outdir, "--requests-used", "1"])
    fres = load(fatal_p)
    check("fatal: rc=2", rc == 2, str(rc))
    check("fatal: honest failed result", fres["status"] == "failed" and bool(fres["errors"]),
          str(fres.get("errors"))[:80])

    # 8g) unmapped contract field -> explicit missing_information, validate notes not fails
    case2 = json.loads(open(case, encoding="utf-8").read())
    case2["output_contract"]["novel_field"] = "object"
    case2_p = os.path.join(tmp, "case_novel.json")
    save(case2_p, case2)
    mi_p = os.path.join(outdir, "result_novel.json")
    run_module("build_result", ["--case-json", case2_p, "--parsed", parsed_p,
                                "--glossary", glossary_p, "--translations", trans_p,
                                "--verification", verif_p, "-o", mi_p,
                                "--report-dir", outdir, "--requests-used", "1"])
    mi = load(mi_p)
    check("contract: unmapped field -> missing_information",
          isinstance(mi.get("novel_field"), dict)
          and mi["novel_field"].get("status") == "missing_information", str(mi.get("novel_field")))
    rc = run_module("validate_result", [mi_p, "--case-json", case2_p])
    check("validate(missing_information): rc=0 (noted, not fatal)", rc == 0, str(rc))

    # 9) failure path: unreadable PDF -> honest unable_to_determine
    garbage = os.path.join(tmp, "garbage.pdf")
    with open(garbage, "wb") as f:
        f.write(b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n")
    gparsed_p = os.path.join(work, "parsed_garbage.json")
    run_module("extract_pdf", [garbage, "-o", gparsed_p])
    gparsed = load(gparsed_p)
    check("failure: extract reports failed", gparsed.get("status") == "failed",
          gparsed.get("status"))
    gres_p = os.path.join(outdir, "result_failed.json")
    run_module("build_result", ["--case-json", case, "--parsed", gparsed_p,
                                "--glossary", glossary_p, "--translations", trans_p,
                                "--verification", verif_p, "-o", gres_p,
                                "--report-dir", outdir, "--requests-used", "2"])
    gres = load(gres_p)
    check("failure: status=unable_to_determine",
          gres["status"] == "unable_to_determine", gres["status"])
    check("failure: errors explained", bool(gres.get("errors")),
          str(gres.get("errors", []))[:80])
    rc = run_module("validate_result", [gres_p, "--case-json", case])
    check("failure: validate rc=0", rc == 0)

    # 10) SKILL.md frontmatter check
    skill_md = open(os.path.join(SKILL, "SKILL.md"), "r", encoding="utf-8").read()
    fm = re.match(r"^---\s*\n(.*?)\n---\s*\n", skill_md, re.S)
    check("SKILL.md: YAML frontmatter present", bool(fm))
    if fm:
        check("SKILL.md: name present", bool(re.search(r"^name:\s*\S+", fm.group(1), re.M)))
        check("SKILL.md: description present", bool(re.search(r"^description:\s*", fm.group(1), re.M)))
    check("SKILL.md: Workflow section", "Workflow" in skill_md or "工作流" in skill_md)
    check("SKILL.md: Validation section", "Validation" in skill_md or "校验" in skill_md)
    check("SKILL.md: Failure modes section", "Failure" in skill_md or "异常" in skill_md)

    # 11) packaging audit
    n, total, problems = tree_audit(SKILL)
    check("package audit: limits & UTF-8 text only", not problems,
          "%d files, %d KB, problems=%s" % (n, total // 1024, problems[:3]))

    print("")
    print("== selftest summary: %d PASS / %d FAIL ==" % (len(PASS), len(FAIL)))
    if FAIL:
        for name, detail in FAIL:
            print("  FAILED: %s %s" % (name, detail))
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
