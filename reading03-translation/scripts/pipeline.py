"""pipeline.py - local/CLI orchestration of the whole translation pipeline.

Runs extraction -> terminology -> (verify -> build -> validate) over given
inputs. The translation step itself (model calls) is normally done by the
agent; provide --translations to run the full chain including verification and
result assembly. Useful for local self-tests and for re-running stages.

Usage:
    python pipeline.py --case-json input/case.json --task-md input/task.md \
        --inputs paper.pdf --translations work/translations.json \
        -o output/result.json [--ocr-dir ocr] [--work work] [--requests-used 12]
"""
import argparse
import importlib.util
import os
import sys

sys.dont_write_bytecode = True  # keep the skill tree free of __pycache__

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import log, work_dir  # noqa: E402


def run_module(name, argv):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(os.path.dirname(os.path.abspath(__file__)), name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sys.argv = [name + ".py"] + argv
    return mod.main()


def main():
    ap = argparse.ArgumentParser(description="Run the translation pipeline stages")
    ap.add_argument("--case-json", required=True)
    ap.add_argument("--task-md", default=None)
    ap.add_argument("--inputs", nargs="+", required=True, help="PDF/TXT source files")
    ap.add_argument("--translations", default=None, help="translations.json from the agent")
    ap.add_argument("--ocr-dir", default=None)
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--work", default=None)
    ap.add_argument("--requests-used", type=int, default=0)
    args = ap.parse_args()

    wd = args.work or work_dir()
    os.makedirs(wd, exist_ok=True)
    out = os.path.abspath(args.out or "result.json")
    report_dir = os.path.dirname(out)

    parsed_path = os.path.join(wd, "parsed.json")
    glossary_path = os.path.join(wd, "glossary.json")
    verif_path = os.path.join(wd, "verification.json")

    log("[1/4] extract_pdf on %s" % args.inputs[0])
    argv = [args.inputs[0], "-o", parsed_path]
    if args.ocr_dir:
        argv += ["--ocr-dir", args.ocr_dir]
    run_module("extract_pdf", argv)

    log("[2/4] extract_terms")
    run_module("extract_terms", [parsed_path, "-o", glossary_path])

    if not args.translations:
        log("no --translations given: stopping after terminology. "
            "The agent must translate and write translations.json, then re-run "
            "with --translations to finish verification + assembly.")
        return 0

    log("[3/4] verify_translation")
    run_module("verify_translation",
               [parsed_path, glossary_path, args.translations, "-o", verif_path])

    log("[4/4] build_result + validate_result")
    argv = ["--case-json", args.case_json, "--parsed", parsed_path,
            "--glossary", glossary_path, "--translations", args.translations,
            "--verification", verif_path, "-o", out,
            "--report-dir", report_dir, "--requests-used", str(args.requests_used)]
    if args.task_md:
        argv += ["--task-md", args.task_md]
    run_module("build_result", argv)
    rc = run_module("validate_result", [out, "--case-json", args.case_json])
    log("pipeline done; result.json -> %s (validate rc=%d)" % (out, rc))
    return rc


if __name__ == "__main__":
    sys.exit(main())
