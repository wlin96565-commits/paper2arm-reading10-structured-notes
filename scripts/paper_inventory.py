#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
paper_inventory.py — 输入材料清点与 PDF 页统计（paper-structured-notes 技能脚本）。

用途（Step 0）：
    清点 /input 下全部文件：路径、大小、SHA-256、格式；对 PDF 尝试给出页数、
    每页字符数（用于识别扫描页/空白页）。结果写入 JSON 供后续步骤引用。

用法：
    python paper_inventory.py --input /input --out /app/work/inventory.json

行为与诚实原则：
    - 只读取与统计，不修改输入文件；
    - PyMuPDF (fitz) 不可用时，PDF 页数字段记 null 并注明 not_available，
      由调用方改用运行时 pdf-text-tool 获取页数；
    - 统计失败的文件单独列在 errors，不影响其他文件；
    - 退出码 0（有错误也输出报告），不因单文件失败而中断。

仅依赖 Python 标准库；fitz 为可选增强。
"""
import argparse
import hashlib
import json
import os
import sys

TEXT_EXTENSIONS = {
    ".pdf": "pdf", ".txt": "text", ".md": "text", ".csv": "data", ".tsv": "data",
    ".json": "data", ".jsonl": "data", ".yaml": "text", ".yml": "text",
    ".doc": "office", ".docx": "office", ".xls": "office", ".xlsx": "office",
    ".ppt": "office", ".pptx": "office", ".png": "image", ".jpg": "image",
    ".jpeg": "image", ".tif": "image", ".tiff": "image", ".zip": "archive",
    ".py": "code", ".ipynb": "code", ".r": "code", ".tex": "text",
}


def sha256_of(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def classify(path):
    ext = os.path.splitext(path)[1].lower()
    return TEXT_EXTENSIONS.get(ext, "other")


def pdf_stats(path):
    """返回 {page_count, per_page_chars, low_text_pages, notes}；fitz 缺失时 page_count=None。"""
    try:
        import fitz  # PyMuPDF（可选增强）
    except ImportError:
        return {
            "page_count": None,
            "per_page_chars": None,
            "low_text_pages": [],
            "notes": "pymupdf not available here; use runtime pdf-text-tool for page stats",
        }
    try:
        doc = fitz.open(path)
        per_page = []
        low = []
        for i, page in enumerate(doc):
            text = page.get_text("text")
            n = len(text.strip())
            per_page.append(n)
            if n < 40:  # 疑似扫描页/空白页（经验阈值，供后续 OCR 决策参考）
                low.append(i + 1)
        return {
            "page_count": doc.page_count,
            "per_page_chars": per_page,
            "low_text_pages": low,
            "notes": "low_text_pages 为字符数<40 的页（疑似扫描/空白页，需结合渲染确认）",
        }
    except Exception as exc:  # 加密、损坏等
        return {
            "page_count": None,
            "per_page_chars": None,
            "low_text_pages": [],
            "notes": "pdf open failed: %s" % exc,
        }


def main(argv=None):
    ap = argparse.ArgumentParser(description="清点输入材料并统计 PDF 页数")
    ap.add_argument("--input", required=True, help="输入目录（如 /input）")
    ap.add_argument("--out", required=True, help="输出 JSON 路径")
    args = ap.parse_args(argv)

    root = os.path.abspath(args.input)
    files = []
    errors = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for fn in sorted(filenames):
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root).replace("\\", "/")
            try:
                entry = {
                    "path": full,
                    "rel": rel,
                    "size": os.path.getsize(full),
                    "sha256": sha256_of(full),
                    "kind": classify(full),
                }
                if entry["kind"] == "pdf":
                    entry["pdf"] = pdf_stats(full)
                files.append(entry)
            except Exception as exc:
                errors.append({"rel": rel, "error": "%s: %s" % (type(exc).__name__, exc)})

    report = {
        "input_root": root,
        "file_count": len(files),
        "files": files,
        "errors": errors,
        "generated_by": "paper_inventory.py",
    }
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print("inventory written: %s (%d files, %d errors)" % (out, len(files), len(errors)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
