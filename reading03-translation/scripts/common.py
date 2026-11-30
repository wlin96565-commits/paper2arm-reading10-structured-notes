"""common.py - shared utilities for the scientific-literature-translation skill.

Pure Python >= 3.8 standard library. No third-party imports.
All JSON is UTF-8 (ensure_ascii=False). All scripts in this package import this module.
"""
import hashlib
import json
import os
import re
import sys
import time

VERSION = "1.0.0"
SKILL_NAME = "scientific-literature-translation"

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

def skill_dir():
    """Directory that contains SKILL.md (env SKILL_DIR overrides)."""
    d = os.environ.get("SKILL_DIR")
    if d and os.path.isdir(d):
        return d
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def input_dir():
    d = os.environ.get("INPUT_DIR")
    if d and os.path.isdir(d):
        return d
    for p in ("/input", "input"):
        if os.path.isdir(p):
            return p
    return "/input"


def work_dir():
    d = os.environ.get("WORK_DIR")
    if d and os.path.isdir(d):
        return d
    for p in ("/app/work", "work"):
        try:
            os.makedirs(p, exist_ok=True)
            if os.path.isdir(p):
                return p
        except OSError:
            pass
    return os.getcwd()


def output_dir():
    d = os.environ.get("OUTPUT_DIR")
    if d and os.path.isdir(d):
        return d
    for p in ("/app/output", "output"):
        try:
            os.makedirs(p, exist_ok=True)
            if os.path.isdir(p):
                return p
        except OSError:
            pass
    return os.getcwd()


# ---------------------------------------------------------------------------
# IO
# ---------------------------------------------------------------------------

def log(msg):
    print(msg, flush=True)


def load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, obj):
    """Atomic write (tmp + rename) so a crash never leaves a corrupt file."""
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, ".%s.tmp.%d" % (os.path.basename(path), os.getpid()))
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return path


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def para_id(page, seq):
    return "P%03d-%02d" % (int(page), int(seq))


# ---------------------------------------------------------------------------
# Text normalization
# ---------------------------------------------------------------------------

_FULLWIDTH = str.maketrans(
    "０１２３４５６７８９％‰－﹣—–．，",
    "0123456789%‰----.,",
)
_SUPER = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")


def norm_text(s):
    """Normalize for token comparison: fullwidth digits, unify minus and micro signs."""
    if s is None:
        return ""
    s = s.translate(_FULLWIDTH)
    s = s.replace("\u00b5", "u").replace("\u03bc", "u")  # micro signs
    s = s.replace("\u2103", "\u00b0C")                    # ℃ -> °C
    s = re.sub(r"[−–—]", "-", s)
    return s


def norm_ws(s):
    return re.sub(r"\s+", " ", (s or "")).strip()


def strip_ws(s):
    return re.sub(r"\s+", "", (s or ""))


# ---------------------------------------------------------------------------
# Scientific token extraction (numbers / units / citations / figrefs / formulas)
# ---------------------------------------------------------------------------

UNITS = [
    "mmol", "kHz", "MHz", "GHz", "kPa", "MPa", "GPa", "keV", "MeV", "GeV",
    "kDa", "rpm", "mL", "ppm", "ppb", "ppt", "mV", "kV", "kW", "MW", "kJ",
    "ng", "ug", "pg", "nm", "um", "mm", "cm", "km", "ms", "min", "hr",
    "Hz", "mg", "kg", "Gb", "Mb", "kb", "bp", "Da", "Pa", "eV", "mV",
    "mA", "bar", "atm", "mol", "mM", "uM", "nM", "pM", "s", "h", "L",
    "ml", "ul", "nl", "pl", "g", "m", "V", "A", "W", "J", "K", "M", "N",
    "%", "‰", "°C", "°F", "×", "x",
]

_UNIT_PAT = r"(?:" + "|".join(re.escape(u) for u in sorted(set(UNITS), key=len, reverse=True)) + r")"
_NUM_CORE = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_SUP_RUN = r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+"
_EXP_PAT = (r"(?:[eE][+-]?\d+)"
            r"|(?:\s*(?:×|x|\*)\s*10\s*(?:\^)?\s*[+-]?\d+)"
            r"|(?:\s*10\s*(?:\^)?\s*" + _SUP_RUN + r")"
            r"|(?:\s*(?:×|x|\*)\s*10\s*" + _SUP_RUN + r")"
            r"|(?:\s*" + _SUP_RUN + r")")
_NUM_PAT = re.compile(
    r"(?<![A-Za-z0-9_])(?P<num>" + _NUM_CORE + r")"
    r"(?P<exp>" + _EXP_PAT + r")?"
    r"(?P<unit>\s*" + _UNIT_PAT + r")?"
    r"(?![A-Za-z0-9_])"
)

_CIT_BRACKET = re.compile(r"[\[［][\d\s,，、;；–—\-]+[\]］]")
_CIT_AUTHYEAR = re.compile(
    r"\([A-Z][A-Za-z\-]+(?:\s+(?:and|&)\s+[A-Z][A-Za-z\-]+)*,?\s+(?:19|20)\d{2}[a-z]?\)"
)
_CIT_ETAL = re.compile(r"\b[A-Z][A-Za-z\-]+\s+et\s+al\.(?:\s*\(?(?:19|20)\d{2}[a-z]?\)?)?")

_FIGREF_EN = re.compile(r"\bFig(?:ure)?s?\.?\s*\d+[a-z]?(?:\s*\([a-z]\))?")
_TABREF_EN = re.compile(r"\bTables?\.?\s*\d+[a-z]?(?:\s*\([a-z]\))?")
_FIGTAB_ZH = re.compile(r"(?:图|表|Fig(?:ure)?s?\.?|Tables?\.?)\s*\.?\s*\d+[a-z]?")
_LATEX_SPAN = re.compile(r"\$[^$]+\$|\\\[[^\]]+\\\]|\\\([^)]+\\\)")

_MATH_SYMS = set("∑∫√±×÷≤≥≈≠∞∈∉⊂⊆→⇒⇔∂∇∆·⊗⊕αβγδεζηθικλμνξπρστυφχψω"
                "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΠΡΣΤΥΦΧΨΩ")


def formula_spans(text):
    """Return list of formula-like spans that must be preserved verbatim."""
    spans = []
    for m in _LATEX_SPAN.finditer(text):
        spans.append(m.group(0))
    # symbol runs: token windows around math symbols / sub-superscripts
    toks = text.split()
    for i, t in enumerate(toks):
        if any(ch in _MATH_SYMS for ch in t) \
                or re.search(r"[A-Za-z0-9)\]}]?[\^_][A-Za-z0-9({]", t) \
                or re.search(r"[\u2080-\u2089\u2070\u207b\u00b9\u00b2\u00b3]", t):
            lo, hi = max(0, i - 1), min(len(toks), i + 2)
            spans.append(" ".join(toks[lo:hi]))
    return spans


def _canon_num(num_text, exp_text):
    try:
        base = float(num_text.replace(",", ""))
    except ValueError:
        return None
    if exp_text:
        e = exp_text.strip()
        try:
            if e[0] in "eE":
                exp = int(e[1:])
            else:
                # forms: "×10^-3", "×10⁻³", "10^5", "10⁻⁵" -> exponent tail only
                body = e.translate(_SUPER)
                m = re.search(r"([+-]?\d+)$", body)
                exp = int(m.group(1)) if m else 0
        except ValueError:
            return None
        base = base * (10.0 ** exp)
    return "%.6g" % base


def number_tokens(text):
    """Return list of (canonical_number, unit_or_None) found in text."""
    out = []
    for m in _NUM_PAT.finditer(norm_text(text)):
        c = _canon_num(m.group("num"), m.group("exp") or "")
        if c is None:
            continue
        u = (m.group("unit") or "").strip()
        out.append((c, u or None))
    return out


_CUES_EN = {
    "neg": r"\b(?:not|no|never|neither|nor|without|unable|fails?|failed|failure|"
            r"lacks?|lacked|lacking|absent|absence|negative|negatively|cannot|can'?t|"
            r"does not|do not|did not|is not|are not|was not|were not|insufficient|"
            r"unlikely|rarely|none|except|exclud(?:e|ing|ed)|prevent(?:s|ed)?|"
            r"inhibit(?:s|ed)?|suppress(?:es|ed)?)\b",
    "cond": r"\b(?:if|unless|when|whenever|provided|assuming|assume|under|only if|"
            r"as long as|in the case|requires?|require that)\b",
    "causal": r"\b(?:because|due to|owing to|since|therefore|thus|hence|consequently|"
              r"as a result|lead(?:s)? to|leading to|led to|result(?:s)? in|resulting in|"
              r"resulted in|induce(?:s|d)|causes?|caused|attribut(?:e|ed|able) to|"
              r"contribut(?:e|es|ed) to|give(?:s)? rise to|gave rise to)\b",
    "concess": r"\b(?:although|though|despite|however|nevertheless|nonetheless|whereas|"
               r"while|yet|in contrast|on the contrary|even though|even if)\b",
}
_CUES_ZH = {
    "neg": "不|无|未|非|没有|缺乏|缺失|无法|未能|不能|抑制|阻止|罕见|不足|从不|绝不|难以",
    "cond": "若|如果|假如|除非|当|一旦|只要|假设|前提|在.*?(?:条件下|情况下|时)",
    "causal": "因为|由于|因此|从而|因而|所以|导致|使得|引起|引发|归因|产生|造成|缘于|故此",
    "concess": "尽管|虽然|然而|但是|不过|而|反而|与此相反|即便|纵使|却",
}


def cue_counts(text, lang="en"):
    """Count negation/conditional/causal/concessive cue occurrences."""
    out = {}
    if lang == "zh":
        for k, pat in _CUES_ZH.items():
            out[k] = len(re.findall(pat, text or ""))
    else:
        for k, pat in _CUES_EN.items():
            out[k] = len(re.findall(pat, (text or "").lower()))
    return out


def scientific_tokens(text):
    """Bundle of everything the verifier compares between source and translation."""
    nums = number_tokens(text)
    return {
        "numbers": [n for n, _ in nums],
        "units": [u for _, u in nums if u],
        "citations": sorted(_CIT_BRACKET.findall(text) + _CIT_AUTHYEAR.findall(text)
                            + _CIT_ETAL.findall(text)),
        "figrefs": sorted(m.group(0) for m in _FIGREF_EN.finditer(text)),
        "tablerefs": sorted(m.group(0) for m in _TABREF_EN.finditer(text)),
        "figtab_nums_zh": sorted(m.group(0) for m in _FIGTAB_ZH.finditer(text)),
        "formulas": [strip_ws(f) for f in formula_spans(text) if len(strip_ws(f)) >= 2],
        "cues": cue_counts(text, "en"),
    }


def ref_numbers(refs):
    """Numbers referenced by Fig./Table markers, for source-vs-translation set compare."""
    return sorted(set(int(n) for r in refs for n in re.findall(r"\d+", r)))
