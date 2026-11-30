"""extract_pdf.py - structure-preserving extraction of scientific papers.

Input: PDF (or plain .txt/.md). Output: parsed.json with stable paragraph IDs,
sections, captions, formulas, citations and per-page text quality stats.

Fallback chain for PDFs (each layer is optional, graceful degradation):
  1. PyMuPDF (fitz)            - layout dict, font sizes, columns
  2. pdfminer.six              - layout objects
  3. pdftotext -layout (CLI)   - line layout only
  4. built-in zlib stream scan - text ops only (no page structure)
  5. OCR hint                  - pages with no text layer are listed in
                                 stats.needs_ocr_pages; merge OCR text with
                                 --ocr-dir DIR/page_NN.txt (from ocr-tool)

Usage:
    python extract_pdf.py paper.pdf -o parsed.json [--ocr-dir DIR] [--page-limit N]
    python extract_pdf.py paper.txt -o parsed.json
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_json, save_json, log, norm_ws, para_id  # noqa: E402

HEADING_PAT = re.compile(
    r"^\s*(?:(?:\d+(?:\.\d+){0,3})?\.?\s*)?"
    r"(Abstract|Introduction|Background|Related\s+Work|Related work|Methods?|"
    r"Materials?(?:\s+and\s+Methods?)?|Experimental\s+(?:Setup|Section)|"
    r"Experiments?|Results?(?:\s+and\s+Discussion)?|Discussion|Conclusions?|"
    r"Summary|Acknowledg(?:e)?ments?|References|Bibliography|Appendix|"
    r"Supplementary(?:\s+Material)?|Keywords?|Index\s+Terms|摘要|引言|前言|方法|"
    r"材料与方法|实验|结果|结果与讨论|讨论|结论|致谢|参考文献|附录|关键词)\s*[.:]?$",
    re.I)
NUMBERED_HEADING = re.compile(r"^\s*\d+(?:\.\d+){0,3}\s+[A-Z][A-Za-z0-9 ,&\-–—:/]{2,70}$")
CAPTION_PAT = re.compile(
    r"^\s*(Fig(?:ure)?s?\.?\s*\d+[a-z]?|Table\s*\d+|Scheme\s*\d+|Algorithm\s*\d+|"
    r"Equation\s*\(?\d+\)?|图\s*\d+|表\s*\d+)[.:]?\s", re.I)
REF_ENTRY = re.compile(r"^\s*\[(\d+)\]\s*\S")
DOI_PAT = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
# "John A. Smith, Li Wei" / "Smith, Wei, and Wang" - separates title from authors
AUTHOR_LINE = re.compile(
    r"^[A-Z][A-Za-z.'\-\s]+(?:,\s*(?:and\s+)?[A-Z][A-Za-z.'\-\s]+)+$")
_MATH_SYM_LINE = "∑∫√±×÷≤≥≈≠∞∈∉⊂⊆→⇒⇔∂∇∆⊗⊕αβγδεζηθλμπστφψω"


def is_heading(line):
    if HEADING_PAT.match(line):
        return True
    if NUMBERED_HEADING.match(line) and len(line.strip()) <= 90:
        return True
    return False


def is_caption(line):
    return bool(CAPTION_PAT.match(line))


def is_formula_line(line):
    if re.search(r"\$\$|\\\[|\\begin\{equation|\\begin\{align", line):
        return True
    syms = sum(1 for ch in line if ch in _MATH_SYM_LINE)
    subs = len(re.findall(r"[_^]\{?[A-Za-z0-9]", line))
    return syms >= 2 or (syms >= 1 and subs >= 1) or subs >= 3


def _unescape(s):
    s = s.replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\")
    return s


# ---------------------------------------------------------------------------
# PDF layer 1-4
# ---------------------------------------------------------------------------

def _pages_fitz(path):
    import fitz  # PyMuPDF
    doc = fitz.open(path)
    pages = []
    for pno in range(len(doc)):
        page = doc[pno]
        d = page.get_text("dict")
        W, H = page.rect.width, page.rect.height
        blocks = []
        for b in d.get("blocks", []):
            if b.get("type") != 0:
                continue
            lines = []
            for l in b.get("lines", []):
                spans = l.get("spans", [])
                txt = "".join(s.get("text", "") for s in spans)
                if not txt.strip():
                    continue
                sizes = [s.get("size", 0.0) for s in spans]
                fonts = [s.get("font", "") for s in spans]
                lines.append({"text": txt,
                              "bbox": l.get("bbox"),
                              "size": max(sizes) if sizes else 0.0,
                              "bold": any("bold" in f.lower() for f in fonts)})
            if lines:
                bbox = b.get("bbox")
                blocks.append({"lines": lines, "bbox": bbox,
                               "text": " ".join(x["text"] for x in lines)})
        pages.append({"page": pno + 1, "blocks": blocks, "width": W, "height": H,
                      "images": len(page.get_images(full=True))})
    doc.close()
    return pages, "pymupdf"


def _pages_pdfminer(path):
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTTextContainer, LTTextLine, LTChar, LTAnno
    pages = []
    for pno, page in enumerate(extract_pages(path)):
        W, H = page.width, page.height
        lines = []
        for el in page:
            if isinstance(el, LTTextContainer):
                for line in el:
                    if isinstance(line, LTTextLine):
                        chars = [c for c in line if isinstance(c, LTChar)]
                        txt = "".join(c.get_text() for c in chars)
                        if not txt.strip():
                            continue
                        sizes = [c.size for c in chars]
                        lines.append({"text": txt, "bbox": line.bbox,
                                      "size": max(sizes) if sizes else 0.0,
                                      "bold": any("bold" in (c.fontname or "").lower()
                                                 for c in chars)})
        # group lines into pseudo-blocks by vertical adjacency
        blocks = []
        for ln in sorted(lines, key=lambda x: (x["bbox"][1], x["bbox"][0])):
            if blocks and abs(ln["bbox"][1] - blocks[-1]["lines"][-1]["bbox"][3]) < 4 \
                    and abs(ln["bbox"][0] - blocks[-1]["lines"][0]["bbox"][0]) < 8:
                blocks[-1]["lines"].append(ln)
                blocks[-1]["text"] += " " + ln["text"]
                b = blocks[-1]["bbox"]
                blocks[-1]["bbox"] = (min(b[0], ln["bbox"][0]), b[1],
                                      max(b[2], ln["bbox"][2]), ln["bbox"][3])
            else:
                blocks.append({"lines": [ln], "bbox": ln["bbox"], "text": ln["text"]})
        pages.append({"page": pno + 1, "blocks": blocks, "width": W, "height": H,
                      "images": 0})
    return pages, "pdfminer"


def _pages_pdftotext(path):
    exe = shutil.which("pdftotext")
    if not exe:
        return None, "pdftotext"
    r = subprocess.run([exe, "-layout", path, "-"], capture_output=True, timeout=300)
    if r.returncode != 0:
        return None, "pdftotext"
    text = r.stdout.decode("utf-8", "replace")
    pages = []
    for pno, chunk in enumerate(text.split("\f")):
        lines = [{"text": x.rstrip(), "bbox": None, "size": 0.0, "bold": False}
                 for x in chunk.splitlines() if x.strip()]
        if lines:
            pages.append({"page": pno + 1, "blocks": [{"lines": lines, "bbox": None,
                                                       "text": " ".join(x["text"] for x in lines)}],
                          "width": 0, "height": 0, "images": 0})
    return pages, "pdftotext"


def _text_builtin(path):
    data = open(path, "rb").read()
    out = []
    for m in re.finditer(rb"stream\r?\n", data):
        start = m.end()
        end = data.find(b"endstream", start)
        if end < 0:
            continue
        raw = data[start:end].rstrip(b"\r\n")
        content = None
        if raw[:2] == b"x\x9c":
            try:
                content = zlib.decompress(raw)
            except Exception:
                content = None
        else:
            content = raw
        if not content:
            continue
        try:
            s = content.decode("latin-1")
        except Exception:
            continue
        # interleave line-break ops (T*, Td) with text-showing ops
        pos = 0
        for tm in re.finditer(r"\(((?:[^()\\]|\\.)*)\)\s*Tj", s):
            if re.search(r"T\*|Td", s[pos:tm.start()]):
                out.append("\n")
            out.append(_unescape(tm.group(1)))
            pos = tm.end()
    return "\n".join(out)


def extract_pages(path):
    """Return (pages, method, warnings). pages: list of dicts (see _pages_fitz)."""
    warnings = []
    pages, method = None, ""
    try:
        pages, method = _pages_fitz(path)
    except ImportError:
        pass
    except Exception as e:
        warnings.append("pymupdf failed: %s" % e)
    if not pages:
        try:
            pages, method = _pages_pdfminer(path)
        except ImportError:
            pass
        except Exception as e:
            warnings.append("pdfminer failed: %s" % e)
    if not pages:
        try:
            pages, method = _pages_pdftotext(path)
        except Exception as e:
            warnings.append("pdftotext failed: %s" % e)
    if not pages:
        txt = _text_builtin(path)
        if txt.strip():
            pages = [{"page": 1, "blocks": [{"lines": [{"text": ln, "bbox": None,
                                                        "size": 0.0, "bold": False}
                                                       for ln in txt.splitlines() if ln.strip()],
                                             "bbox": None, "text": txt}],
                      "width": 0, "height": 0, "images": 0}]
            method = "builtin"
            warnings.append("used built-in stream scan; page/column layout lost")
    return pages, method, warnings


# ---------------------------------------------------------------------------
# Structure assembly
# ---------------------------------------------------------------------------

def _kind_and_split(block_lines):
    """Split block lines into (kind, text) units on headings/captions/formulas/gaps."""
    units = []
    cur = []
    for ln in block_lines:
        t = ln["text"].strip()
        if not t:
            if cur:
                units.append(("body", " ".join(cur)))
                cur = []
            continue
        kind = None
        if is_heading(t):
            kind = "heading"
        elif is_caption(t):
            kind = "caption"
        elif is_formula_line(t):
            kind = "formula"
        elif cur and AUTHOR_LINE.match(t):
            # author line right after the title -> separate unit
            units.append(("body", " ".join(cur)))
            cur = []
        if kind:
            if cur:
                units.append(("body", " ".join(cur)))
                cur = []
            units.append((kind, t))
        else:
            cur.append(t)
    if cur:
        units.append(("body", " ".join(cur)))
    return units


def build_parsed(pages, method, warnings, source_name):
    paragraphs, sections, figures, formulas, bib, seen = [], [], [], [], [], set()
    current_section = "Front matter"
    seq = 0
    title, authors, abstract_parts, doi, in_abstract = None, [], [], None, False
    title_size = -1.0

    for pg in pages:
        pno = pg["page"]
        blocks = pg.get("blocks") or []
        W = pg.get("width") or 0
        # column assignment
        narrow = [b for b in blocks if b.get("bbox") and (b["bbox"][2] - b["bbox"][0]) <= 0.55 * W]
        left = [b for b in narrow if b["bbox"][0] < 0.5 * W]
        right = [b for b in narrow if b["bbox"][0] >= 0.5 * W]
        two_col = bool(W and len(left) >= 2 and len(right) >= 2)

        def col_of(b):
            if not b.get("bbox"):
                return 0
            x0, _, x1, _ = b["bbox"]
            if W and (x1 - x0) > 0.55 * W:
                return -1
            if two_col:
                return 0 if ((x0 + x1) / 2) < 0.5 * W else 1
            return 0

        ordered = sorted(blocks, key=lambda b: (0 if col_of(b) == -1 else 1 + col_of(b),
                                                b["bbox"][1] if b.get("bbox") else 0,
                                                b["bbox"][0] if b.get("bbox") else 0))
        for bidx, blk in enumerate(ordered):
            lines = blk.get("lines") or []
            btext = norm_ws(blk.get("text") or "")
            if not btext:
                continue
            # dedup only short blocks (running headers/footers); never drop
            # legitimate repeated paragraphs (段落全: no paragraph may vanish)
            if len(btext) < 60 and btext in seen:
                continue
            seen.add(btext)
            for kind, text in _kind_and_split(lines):
                seq += 1
                pid = para_id(pno, seq)
                sec = current_section
                sz = max((ln["size"] for ln in lines if ln["text"].strip()), default=0.0)
                if kind == "heading":
                    sec_name = re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", text).strip(" .:")
                    sections.append({"name": sec_name, "page": pno})
                    current_section = sec_name
                    sec = sec_name
                    if re.match(r"^\s*Abstract\b", text, re.I):
                        in_abstract = True
                    elif in_abstract and re.match(r"^\s*(?:Introduction|1\b)", text, re.I):
                        in_abstract = False
                elif kind == "caption":
                    m = CAPTION_PAT.match(text)
                    fid = m.group(1) if m else "?"
                    ftype = "table" if re.match(r"^(Table|表)", fid) else "figure"
                    figures.append({"id": fid, "type": ftype, "page": pno, "caption_en": text,
                                    "para_id": pid})
                elif kind == "formula":
                    formulas.append({"id": "eq-%s" % pid, "page": pno, "text": text})
                if title is None or (pno == 1 and sz > title_size and kind == "body"
                                     and len(text) <= 300):
                    title = text
                    title_size = sz
                if in_abstract and kind == "body":
                    abstract_parts.append(text)
                m = DOI_PAT.search(text)
                if m:
                    doi = m.group(0)
                if kind == "ref_entry" or (current_section.lower().startswith("reference")
                                           and REF_ENTRY.match(text)):
                    mn = REF_ENTRY.match(text)
                    if mn:
                        bib.append({"n": int(mn.group(1)), "entry": text, "page": pno})
                        paragraphs.append({"id": pid, "page": pno, "section": sec,
                                           "kind": "ref_entry", "col": col_of(blk),
                                           "text": text, "continued": False,
                                           "continuation_of": None,
                                           "evidence": {"page": pno, "block": bidx,
                                                        "quote": text[:200]}})
                        continue
                paragraphs.append({"id": pid, "page": pno, "section": sec, "kind": kind,
                                   "col": col_of(blk), "text": text,
                                   "continued": False, "continuation_of": None,
                                   "evidence": {"page": pno, "block": bidx,
                                                "quote": text[:200]}})
        # per-page images without captions still recorded
        if pg.get("images") and not any(f["page"] == pno for f in figures):
            figures.append({"id": "Fig. (uncaptioned)", "type": "figure", "page": pno,
                            "caption_en": "", "para_id": None})

    # cross-page continuation linking
    for i in range(1, len(paragraphs)):
        prev, cur = paragraphs[i - 1], paragraphs[i]
        if (prev["kind"] in ("body",) and cur["kind"] == "body"
                and prev["text"] and not re.search(r"[.?!:;，。？！；：)]$", prev["text"].rstrip())
                and cur["text"] and cur["text"][0].islower()):
            prev["continued"] = True
            cur["continuation_of"] = prev["id"]

    # reference numbering gaps
    bib_nums = sorted(b.get("n") for b in bib)
    ref_issues = []
    if bib_nums:
        missing = [n for n in range(1, bib_nums[-1] + 1) if n not in bib_nums]
        if missing:
            ref_issues = missing

    chars_per_page = {}
    for pg in pages:
        n = sum(len((b.get("text") or "")) for b in pg.get("blocks", []))
        chars_per_page[pg["page"]] = n
    low_text = [p for p, n in chars_per_page.items() if n < 150]
    needs_ocr = [p for p, n in chars_per_page.items() if n < 50]
    texted = [p for p, n in chars_per_page.items() if n >= 150]
    status = "ok"
    if needs_ocr and len(needs_ocr) == len(pages):
        status = "ocr_needed"
    elif needs_ocr or (low_text and len(texted) < max(1, len(pages) * 0.5)):
        status = "partial"

    # authors: first author-style line on page 1 following the title
    authors = []
    p1 = [p for p in paragraphs if p["page"] == 1]
    for p in p1[1:6]:
        if AUTHOR_LINE.match(p["text"].strip()):
            authors = [a.strip() for a in re.split(r",\s*(?:and\s+)?", p["text"].strip())
                       if a.strip()]
            break

    metadata = {
        "title": (title or "").strip(),
        "authors": authors,
        "venue": "",
        "doi": doi or "",
        "abstract_en": norm_ws(" ".join(abstract_parts)),
    }
    parsed = {
        "status": status,
        "method": method,
        "files": [{"name": os.path.basename(source_name), "path": source_name}],
        "metadata": metadata,
        "sections": sections,
        "paragraphs": paragraphs,
        "figures_tables": figures,
        "formulas": formulas,
        "citations": {"in_text": [], "bibliography": bib,
                      "missing_numbers": ref_issues},
        "stats": {"pages": len(pages), "chars": sum(chars_per_page.values()),
                  "chars_per_page": chars_per_page,
                  "text_ratio": (len(texted) / len(pages)) if pages else 0.0,
                  "low_text_pages": low_text, "needs_ocr_pages": needs_ocr},
        "warnings": warnings,
    }
    return parsed


def build_from_plaintext(path):
    text = open(path, "r", encoding="utf-8", errors="replace").read()
    pages = []
    for pno, chunk in enumerate(text.split("\f")):
        lines = [{"text": x.rstrip(), "bbox": None, "size": 0.0, "bold": False}
                 for x in chunk.splitlines() if x.strip()]
        if lines:
            pages.append({"page": pno + 1, "width": 0, "height": 0, "images": 0,
                          "blocks": [{"lines": lines, "bbox": None,
                                      "text": " ".join(x["text"] for x in lines)}]})
    parsed = build_parsed(pages, "plaintext", ["plain text input; page numbers unknown, line-based evidence"],
                          path)
    # line-based evidence for plaintext
    line_of = {}
    for pg in pages:
        for i, ln in enumerate(pg["blocks"][0]["lines"], 1):
            line_of[ln["text"][:60]] = i
    for p in parsed["paragraphs"]:
        p["evidence"] = {"page": p["page"], "line": line_of.get(p["text"][:60], 0),
                         "quote": p["text"][:200]}
    return parsed


def merge_ocr(parsed, ocr_dir):
    import glob
    n = 0
    for pg in parsed["stats"]["needs_ocr_pages"]:
        f = os.path.join(ocr_dir, "page_%02d.txt" % pg)
        if not os.path.isfile(f):
            continue
        txt = open(f, "r", encoding="utf-8", errors="replace").read()
        seq = max(int(p["id"].split("-")[1]) for p in parsed["paragraphs"] if p["page"] == pg) if any(
            p["page"] == pg for p in parsed["paragraphs"]) else 0
        for chunk in re.split(r"\n\s*\n", txt):
            if not chunk.strip():
                continue
            seq += 1
            parsed["paragraphs"].append({
                "id": para_id(pg, seq), "page": pg, "section": parsed["sections"][-1]["name"]
                if parsed["sections"] else "OCR", "kind": "body", "col": 0,
                "text": norm_ws(chunk), "continued": False, "continuation_of": None,
                "evidence": {"page": pg, "quote": norm_ws(chunk)[:200], "ocr": True}})
        n += 1
    if n:
        parsed["paragraphs"].sort(key=lambda p: (p["page"], int(p["id"].split("-")[1])))
        parsed["method"] += "+ocr"
        parsed["warnings"].append("merged OCR text for %d page(s) from %s" % (n, ocr_dir))


def main():
    ap = argparse.ArgumentParser(description="Structure-preserving paper extraction")
    ap.add_argument("input", help="PDF or plain-text file")
    ap.add_argument("-o", "--out", default="parsed.json")
    ap.add_argument("--ocr-dir", default=None, help="directory with page_NN.txt OCR outputs")
    ap.add_argument("--page-limit", type=int, default=0, help="max pages (0 = all)")
    args = ap.parse_args()

    if not os.path.isfile(args.input):
        log("FATAL: input not found: %s" % args.input)
        sys.exit(2)

    ext = os.path.splitext(args.input)[1].lower()
    if ext in (".txt", ".md", ".text"):
        parsed = build_from_plaintext(args.input)
        parsed["files"][0]["bytes"] = os.path.getsize(args.input)
        save_json(args.out, parsed)
        log("extract_pdf(plaintext): %d paragraphs -> %s" % (len(parsed["paragraphs"]), args.out))
        return 0

    pages, method, warnings = extract_pages(args.input)
    if not pages:
        parsed = {
            "status": "failed",
            "method": "none",
            "files": [{"name": os.path.basename(args.input), "path": args.input,
                       "bytes": os.path.getsize(args.input)}],
            "metadata": {}, "sections": [], "paragraphs": [], "figures_tables": [],
            "formulas": [], "citations": {"in_text": [], "bibliography": [],
                                          "missing_numbers": []},
            "stats": {"pages": 0, "chars": 0, "chars_per_page": {},
                      "text_ratio": 0.0, "low_text_pages": [], "needs_ocr_pages": []},
            "warnings": warnings + ["no text extracted by any layer; try ocr-tool"],
        }
        save_json(args.out, parsed)
        log("extract_pdf: FAILED - no text layer; parsed.json has status=failed")
        return 0

    if args.page_limit:
        pages = pages[: args.page_limit]
    parsed = build_parsed(pages, method, warnings, args.input)
    parsed["files"][0]["bytes"] = os.path.getsize(args.input)
    if args.ocr_dir and parsed["stats"]["needs_ocr_pages"]:
        merge_ocr(parsed, args.ocr_dir)
    save_json(args.out, parsed)
    log("extract_pdf: status=%s method=%s pages=%d paragraphs=%d ocr_pages=%s -> %s"
        % (parsed["status"], method, len(pages), len(parsed["paragraphs"]),
           parsed["stats"]["needs_ocr_pages"], args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
