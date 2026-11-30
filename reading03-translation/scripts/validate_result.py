"""validate_result.py - contract compliance check for result.json (exit 0/1).

Checks: file parses, case_id matches the case json, status is a valid enum,
every output_contract field exists at the result root with a non-null value,
paragraph IDs are unique, evidence is present, and the verification summary is
internally consistent. Used as the final self-check before delivering.

Usage:
    python validate_result.py result.json --case-json case.json
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_json  # noqa: E402

STATUS_ENUM = ("success", "partial", "unable_to_determine", "failed")


def main():
    ap = argparse.ArgumentParser(description="Validate result.json against the output contract")
    ap.add_argument("result")
    ap.add_argument("--case-json", default=None)
    args = ap.parse_args()

    problems = []
    notes = []
    result = load_json(args.result)
    if result is None:
        print("FATAL: %s missing or not valid JSON" % args.result)
        return 1
    if not isinstance(result, dict):
        problems.append(("root", "result.json root must be an object"))

    case = load_json(args.case_json) if args.case_json else None
    case_id = (case or {}).get("case_id")
    if case_id and result.get("case_id") != case_id:
        problems.append(("case_id", "mismatch: result=%r case=%r" % (result.get("case_id"), case_id)))
    if not result.get("case_id"):
        problems.append(("case_id", "missing"))

    st = result.get("status")
    if st not in STATUS_ENUM:
        problems.append(("status", "invalid: %r (allowed: %s)" % (st, "|".join(STATUS_ENUM))))

    contract = {}
    if case and isinstance(case.get("output_contract"), dict):
        contract = case["output_contract"]
    fields = list(contract.keys())
    if "case_id" not in fields:
        fields.insert(0, "case_id")
    for f in fields:
        if f not in result:
            problems.append((f, "contract field missing from result root"))
        elif result[f] is None:
            problems.append((f, "contract field is null"))
        elif isinstance(result[f], dict) and result[f].get("status") == "missing_information":
            # honest, explicitly declared gap: allowed, but reported
            notes.append((f, "missing_information (%s)"
                          % (result[f].get("reason") or "no reason")))

    paras = result.get("paragraphs") or []
    ids = [p.get("id") for p in paras]
    if len(ids) != len(set(ids)):
        problems.append(("paragraphs", "duplicate paragraph ids"))
    bad_evidence = [p.get("id") for p in paras
                    if not (p.get("evidence") or {}).get("quote")]
    if bad_evidence:
        problems.append(("paragraphs", "missing evidence.quote: %s" % bad_evidence[:5]))
    empty_zh = sum(1 for p in paras if not p.get("translation_zh"))
    if empty_zh and result.get("status") == "success":
        problems.append(("status", "status=success but %d paragraph(s) untranslated" % empty_zh))

    vs = (result.get("verification") or {}).get("summary") or {}
    if isinstance(vs, dict) and vs.get("fail", 0) and result.get("status") == "success":
        problems.append(("status", "status=success but verification has fail=%s" % vs.get("fail")))
    vstatus = (result.get("verification") or {}).get("status")
    if result.get("status") == "success" and vstatus not in ("pass", "partial"):
        problems.append(("status", "status=success but verification.status=%s "
                                    "(must be pass or partial, verification required)"
                         % vstatus))
    pending = [c for c in (result.get("verification") or {}).get("corrections", [])
               if c.get("status") == "pending" and c.get("severity") in ("critical", "major")]
    if pending and result.get("status") == "success":
        problems.append(("status", "status=success but %d critical/major corrections pending"
                         % len(pending)))

    if problems:
        print("validate_result: FAIL (%d problem(s))" % len(problems))
        for where, what in problems:
            print("  - [%s] %s" % (where, what))
        return 1
    print("validate_result: PASS (contract fields=%d, paragraphs=%d, status=%s)"
          % (len(fields), len(paras), st))
    for where, what in notes:
        print("  note - [%s] %s" % (where, what))
    return 0


if __name__ == "__main__":
    sys.exit(main())
