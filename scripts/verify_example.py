#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_example.py — 参数核验代码示例（纯示意，不含任何官方案例数据）。

用途：给执行 Agent 一个「如何写参数核验脚本」的可运行模板：
  1) 从提取的原文数据构造 inputs（每项带锚点与引句，数据只来自原文）；
  2) 按原文公式计算；
  3) 与原文报告值对比，输出 verification_report.json 结构；
  4) 缺失输入显式列出，绝不编造。

运行：python verify_example.py
依赖：仅标准库。真实案例请在 /app/output/verification/verify_<topic>.py 中
     替换 EXAMPLE 标记的数据并保持本结构。
"""
import json
import statistics

# ---- 示例数据（全部为虚构示意，仅演示结构）----
REPORTED = 42.0          # 原文报告值（示例）
INPUTS = [                # 原文提取值（示例），每项带锚点+引句
    {"param": "x_i", "values": [10.0, 12.0, 20.0], "anchor": "[paper.pdf | p3 | §Methods | Table 1]",
     "quote": "…x_i = 10, 12, 20…"},   # 示例引句
]

MISSING_INPUTS = []       # 真实案例中缺失的输入写在这里


def compute_mean(values):
    if not values:
        raise ValueError("empty input; list it in missing_inputs instead of fabricating")
    return statistics.mean(values)


def main():
    out = {
        "topic": "example_mean_verification",
        "script": "verify_example.py",
        "expected": [{"param": "mean_x", "value": REPORTED, "unit": "a.u.", "anchor": "示例锚点"}],
        "computed": [],
        "match": "no",
        "discrepancy": "",
        "possible_cause": "",
        "inputs": INPUTS,
        "missing_inputs": MISSING_INPUTS,
        "run": {"command": "python verify_example.py", "exit_code": 0,
                "stdout_file": "verification_example_stdout.txt", "status": "ok"},
    }
    try:
        vals = [v["values"] for v in INPUTS if v["param"] == "x_i"][0]
        computed = compute_mean(vals)
        out["computed"].append({"param": "mean_x", "value": computed, "unit": "a.u.",
                                "how": "mean(x_i) = sum(x_i)/n"})
        out["match"] = "yes" if abs(computed - REPORTED) < 1e-9 else "no"
        if out["match"] == "no":
            out["discrepancy"] = "computed=%s vs reported=%s" % (computed, REPORTED)
            out["possible_cause"] = "原文报告值可能是四舍五入、另一组样本或笔误（示例说明）"
    except IndexError:
        out["missing_inputs"].append("x_i")
        out["run"]["status"] = "partial"
        out["discrepancy"] = "input missing; no value fabricated"
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
