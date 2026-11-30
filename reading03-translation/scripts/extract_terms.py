"""extract_terms.py - scientific terminology extraction and glossary seed.

Reads parsed.json (from extract_pdf.py) and emits glossary.json: candidate terms
with frequency, sources (paragraph ids), abbreviations, seeded Chinese
translations, and confidence. The translation agent then fills `zh` for all
entries and locks the glossary before translating the body.

Usage:
    python extract_terms.py parsed.json -o glossary.json [--max-terms 200]
"""
import argparse
import re
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import log, load_json, save_json  # noqa: E402

# Seed dictionary: widely used scientific terms with conventional Chinese
# translations. This is a SEED, not a rule: the agent may override a seed value
# when the paper's domain requires it, but must record the reason in `notes`.
SEED = {
    "accuracy": "准确率", "precision": "精确率", "recall": "召回率",
    "loss": "损失", "loss function": "损失函数", "gradient": "梯度",
    "gradient descent": "梯度下降", "learning rate": "学习率",
    "neural network": "神经网络", "deep learning": "深度学习",
    "machine learning": "机器学习", "artificial intelligence": "人工智能",
    "training set": "训练集", "test set": "测试集", "validation set": "验证集",
    "dataset": "数据集", "data set": "数据集", "sample": "样本", "feature": "特征",
    "label": "标签", "classification": "分类", "regression": "回归",
    "clustering": "聚类", "prediction": "预测", "inference": "推理",
    "probability": "概率", "distribution": "分布", "expectation": "期望",
    "variance": "方差", "standard deviation": "标准差", "mean": "均值",
    "median": "中位数", "correlation": "相关性", "coefficient": "系数",
    "parameter": "参数", "hyperparameter": "超参数", "matrix": "矩阵",
    "vector": "向量", "eigenvalue": "特征值", "algorithm": "算法",
    "optimization": "优化", "convergence": "收敛", "iteration": "迭代",
    "epoch": "轮次", "batch": "批次", "overfitting": "过拟合",
    "generalization": "泛化", "regularization": "正则化", "robustness": "鲁棒性",
    "sensitivity": "敏感性", "specificity": "特异性",
    "confidence interval": "置信区间", "p-value": "p 值", "p value": "p 值",
    "null hypothesis": "零假设", "significance": "显著性",
    "statistical significance": "统计显著性", "error rate": "错误率",
    "throughput": "吞吐量", "latency": "延迟", "scalability": "可扩展性",
    "bandwidth": "带宽", "temperature": "温度", "pressure": "压力",
    "volume": "体积", "density": "密度", "mass": "质量", "energy": "能量",
    "power": "功率", "voltage": "电压", "current": "电流", "resistance": "电阻",
    "frequency": "频率", "wavelength": "波长", "velocity": "速度",
    "acceleration": "加速度", "force": "力", "momentum": "动量",
    "entropy": "熵", "enthalpy": "焓", "equilibrium": "平衡",
    "concentration": "浓度", "solution": "溶液", "solvent": "溶剂",
    "catalyst": "催化剂", "reaction": "反应", "oxidation": "氧化",
    "reduction": "还原", "synthesis": "合成", "compound": "化合物",
    "molecule": "分子", "atom": "原子", "ion": "离子", "electron": "电子",
    "proton": "质子", "neutron": "中子", "cell": "细胞", "tissue": "组织",
    "organ": "器官", "protein": "蛋白质", "enzyme": "酶", "gene": "基因",
    "genome": "基因组", "chromosome": "染色体", "transcription": "转录",
    "expression": "表达", "mutation": "突变", "phenotype": "表型",
    "genotype": "基因型", "pathway": "通路", "signaling pathway": "信号通路",
    "metabolism": "代谢", "inhibitor": "抑制剂", "antibody": "抗体",
    "antigen": "抗原", "virus": "病毒", "bacteria": "细菌", "infection": "感染",
    "immune response": "免疫应答", "inflammation": "炎症", "apoptosis": "细胞凋亡",
    "proliferation": "增殖", "differentiation": "分化", "receptor": "受体",
    "ligand": "配体", "assay": "测定", "in vitro": "体外", "in vivo": "体内",
    "clinical trial": "临床试验", "patient": "患者", "cohort": "队列",
    "dose": "剂量", "placebo": "安慰剂", "biomarker": "生物标志物",
    "imaging": "成像", "microscopy": "显微术", "spectroscopy": "光谱",
    "chromatography": "色谱", "electron microscopy": "电子显微术",
    "data": "数据", "model": "模型", "method": "方法", "result": "结果",
    "experiment": "实验", "observation": "观察", "measurement": "测量",
    "analysis": "分析", "hypothesis": "假设", "theory": "理论",
    "evidence": "证据", "limitation": "局限性", "conclusion": "结论",
    "objective": "目标", "background": "背景",
    "materials and methods": "材料与方法", "random forest": "随机森林",
    "support vector machine": "支持向量机", "convolutional neural network": "卷积神经网络",
    "recurrent neural network": "循环神经网络", "attention mechanism": "注意力机制",
    "transformer": "Transformer（原文）", "large language model": "大语言模型",
    "natural language processing": "自然语言处理", "computer vision": "计算机视觉",
    "reinforcement learning": "强化学习", "unsupervised learning": "无监督学习",
    "supervised learning": "有监督学习", "semi-supervised learning": "半监督学习",
    "cross-validation": "交叉验证", "ablation": "消融", "benchmark": "基准",
    "baseline": "基线", "state of the art": "最先进水平", "ground truth": "真值",
    "transfer learning": "迁移学习", "fine-tuning": "微调", "embedding": "嵌入",
    "tokenization": "分词", "perplexity": "困惑度", "beam search": "束搜索",
    "attention": "注意力", "activation function": "激活函数",
    "backpropagation": "反向传播", "dropout": "Dropout（原文）",
    "batch normalization": "批归一化", "residual connection": "残差连接",
    "convolution": "卷积", "pooling": "池化", "stride": "步长", "kernel": "卷积核",
    "decoder": "解码器", "encoder": "编码器", "hidden state": "隐状态",
    "weight": "权重", "bias": "偏置", "overfit": "过拟合", "underfit": "欠拟合",
    "bootstrap": "自助法", "outlier": "离群值", "imputation": "插补",
    "normalization": "归一化", "standardization": "标准化",
    "evaluation": "评估", "metric": "指标", "threshold": "阈值",
    "true positive": "真阳性", "false positive": "假阳性",
    "true negative": "真阴性", "false negative": "假阴性",
}

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "these", "those", "from",
    "were", "are", "was", "has", "have", "had", "not", "but", "its", "their",
    "our", "into", "than", "then", "them", "they", "which", "while", "when",
    "where", "also", "each", "other", "both", "some", "such", "more", "most",
    "less", "between", "among", "over", "under", "after", "before", "during",
    "using", "based", "shown", "used", "results", "methods", "method",
    "analysis", "figure", "table", "study", "studies", "research", "paper",
    "section", "however", "therefore", "although", "because", "through",
    "within", "without", "above", "below", "about", "across", "along",
    "around", "against", "among", "according", "new", "novel", "proposed",
    "present", "different", "important", "significant", "high", "low",
    "higher", "lower", "large", "small", "various", "several", "many",
    "number", "total", "average", "respectively", "approximately", "overall",
}

# Function words trimmed from the edges of multi-word candidates.
_EDGE = re.compile(r"^(?:the|a|an|of|for|and|with|in|on|by|to|using|based|via|from|our|their|its)\s+", re.I)
_EDGE2 = re.compile(r"\s+(?:of|for|and|with|in|on|by|to|using|based|via|from)$", re.I)
# Sentence-initial noise words that disqualify a multi-word candidate.
_FIRST = re.compile(
    r"^(?:we|our|this|these|those|the|a|an|it|they|their|its|in|to|for|by|on|with|"
    r"however|finally|notably|thus|then|here|there|when|where|which|both|each|such|"
    r"all|some|one|two|three|first|second|third|also|although|because|despite|due|"
    r"according|instead|moreover|furthermore|unlike|while|whereas|if|as|of|and|or|"
    r"but|not|no|is|are|was|were|be|been|being|at|from|into|through|without|under|"
    r"over|after|before|during|between|among|typically|commonly|often|recently|"
    r"importantly|interestingly|surprisingly|more|most|many|few|several|various|"
    r"other|another|each|every|same|different|new|novel|given|namely|e\.g|i\.e)\b", re.I)

_ABBR = re.compile(r"\b[A-Z]{2,8}\b")
_FULLFORM_THEN_ABBR = re.compile(
    r"([A-Z][A-Za-z0-9\-]{2,}(?:\s+[A-Za-z0-9\-]{1,24}){0,5})\s*\(([A-Z]{2,8})\)")
_ABBR_THEN_FULLFORM = re.compile(
    r"\b([A-Z]{2,8})\s*\(([A-Z][A-Za-z0-9\-]{2,}(?:\s+[A-Za-z0-9\-]{1,24}){0,5})\)")
_MULTIWORD = re.compile(r"\b(?:[A-Z][a-z0-9\-]{1,24}\s+){1,4}[A-Z][a-z0-9\-]{1,24}\b")
_SUFFIX = re.compile(
    r"\b[a-z][a-z\-]{3,}?(?:ation|tion|ity|ase|ome|omics|osis|ogenesis|genesis|"
    r"lysis|metry|graphy|ploidy|ane|ene|yne|ol|one|al|ide|ivity|ability)\b")


def _boundary_ok(text, term):
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])", text) is not None


def main():
    ap = argparse.ArgumentParser(description="Extract terminology glossary from parsed.json")
    ap.add_argument("parsed", help="parsed.json produced by extract_pdf.py")
    ap.add_argument("-o", "--out", default="glossary.json")
    ap.add_argument("--max-terms", type=int, default=200)
    args = ap.parse_args()

    parsed = load_json(args.parsed)
    if not parsed:
        log("FATAL: cannot read %s" % args.parsed)
        sys.exit(2)

    paras = {p["id"]: p for p in parsed.get("paragraphs", [])}
    texts = {}
    full_text = ""
    title_text = (parsed.get("metadata") or {}).get("title", "") or ""
    abstract_text = (parsed.get("metadata") or {}).get("abstract_en", "") or ""
    for pid, p in paras.items():
        if p.get("kind") in ("body", "heading", "caption", "table_text"):
            texts[pid] = p.get("text", "") or ""
            full_text += " " + texts[pid]
    full_lower = full_text.lower()

    terms = {}  # canonical lower -> record

    def add(term, zh=None, ttype="candidate", abbrev=None, definition=None, confidence="low", notes=""):
        term = norm_edge(term)
        if not term or len(term) < 2:
            return
        key = term.lower()
        if key in STOPWORDS:
            return
        rec = terms.get(key)
        if rec is None:
            rec = {"term": term, "type": ttype, "abbrev": abbrev, "definition": definition,
                   "zh": zh, "domain": "", "frequency": 0, "sources": [],
                   "in_title": False, "confidence": confidence, "variants": [],
                   "notes": notes}
            terms[key] = rec
        if zh and not rec.get("zh"):
            rec["zh"] = zh
        if abbrev and not rec.get("abbrev"):
            rec["abbrev"] = abbrev
        if definition and not rec.get("definition"):
            rec["definition"] = definition
        return rec

    def norm_edge(t):
        t = re.sub(r"\s+", " ", t).strip()
        if t.lower() in SEED:
            return t
        t = _EDGE.sub("", t)
        t = _EDGE2.sub("", t)
        return t.strip()

    def count_occ(term_lower):
        n = 0
        for t in texts.values():
            t = t.lower()
            n += len(re.findall(r"(?<![a-z0-9])" + re.escape(term_lower) + r"(?![a-z0-9])", t))
        return n

    def sources_of(term_lower):
        ids = []
        for pid, t in texts.items():
            if re.search(r"(?<![a-z0-9])" + re.escape(term_lower) + r"(?![a-z0-9])", t.lower()):
                ids.append(pid)
        return ids

    # 1) abbreviation pairs (full form + abbrev)
    for t in list(texts.values()) + [title_text, abstract_text]:
        for m in _FULLFORM_THEN_ABBR.finditer(t):
            full, ab = m.group(1), m.group(2)
            zh = SEED.get(full.strip().lower())
            rec = add(full, zh=zh, ttype="multiword", abbrev=ab, definition=full,
                      confidence="high", notes="缩写定义式")
            if rec:
                rec["variants"] = sorted(set(rec["variants"] + [ab]))
            rec2 = add(ab, zh=zh if zh else ab, ttype="abbrev", definition=full,
                       confidence="high", notes="缩写，全称见 definition")
            if rec2:
                rec2["variants"] = sorted(set(rec2["variants"] + [full.strip()]))
        for m in _ABBR_THEN_FULLFORM.finditer(t):
            ab, full = m.group(1), m.group(2)
            zh = SEED.get(full.strip().lower())
            rec = add(full, zh=zh, ttype="multiword", abbrev=ab, definition=full,
                      confidence="high", notes="缩写定义式")
            if rec:
                rec["variants"] = sorted(set(rec["variants"] + [ab]))
            rec2 = add(ab, zh=zh if zh else ab, ttype="abbrev", definition=full,
                       confidence="high", notes="缩写，全称见 definition")
            if rec2:
                rec2["variants"] = sorted(set(rec2["variants"] + [full.strip()]))

    # 2) multi-word capitalized phrases
    for t in list(texts.values()) + [title_text, abstract_text]:
        for m in _MULTIWORD.finditer(t):
            cand = norm_edge(m.group(0))
            if not cand or " " not in cand:
                continue
            if _FIRST.match(cand):
                continue
            key = cand.lower()
            n = count_occ(key)
            if n < 2 and key not in SEED and cand not in title_text:
                continue
            add(cand, zh=SEED.get(key), ttype="multiword",
                confidence="high" if (key in SEED or cand in title_text) else "medium")

    # 3) suffix keywords with enough frequency
    for m in _SUFFIX.finditer(full_text):
        w = m.group(0)
        if w in STOPWORDS or w in SEED:
            continue
        n = count_occ(w)
        if n >= 3:
            add(w, zh=SEED.get(w), ttype="keyword", confidence="medium")

    # 4) seed dictionary hits anywhere (>=1 occurrence)
    for k, zh in SEED.items():
        if count_occ(k) >= 1:
            add(k, zh=zh, ttype="keyword",
                confidence="high" if k in title_text.lower() else "medium",
                notes="内置种子词表")

    # 5) remaining single abbreviations without definition
    for m in _ABBR.finditer(full_text):
        ab = m.group(0)
        if ab in STOPWORDS or ab.lower() in terms:
            continue
        n = count_occ(ab)
        if n >= 2:
            add(ab, zh=ab, ttype="abbrev", confidence="low",
                notes="未找到展开式，保留原文缩写")

    # finalize: frequency / sources / in_title / sort by importance
    ttl_lower = title_text.lower()
    for key, rec in terms.items():
        rec["frequency"] = count_occ(key)
        rec["sources"] = sources_of(key)
        rec["in_title"] = (key in ttl_lower)
        if rec["zh"] is None:
            rec["zh"] = SEED.get(key)

    ordered = sorted(terms.values(), key=lambda r: (
        0 if r["in_title"] else 1,
        0 if r["confidence"] == "high" else 1,
        -r["frequency"],
        r["term"].lower(),
    ))
    if args.max_terms:
        ordered = ordered[: args.max_terms]

    filled = sum(1 for r in ordered if r.get("zh"))
    glossary = {
        "terms": ordered,
        "stats": {"candidates": len(ordered), "seeded": sum(1 for r in ordered if r["term"].lower() in SEED),
                  "filled": filled, "unfilled": len(ordered) - filled},
        "note": "Agent must fill `zh` for every entry (or set zh=原文保留 with notes) "
                "and lock the glossary before translating the body.",
    }
    save_json(args.out, glossary)
    log("extract_terms: %d terms -> %s (filled=%d unfilled=%d)"
        % (len(ordered), args.out, filled, len(ordered) - filled))
    return 0


if __name__ == "__main__":
    sys.exit(main())
