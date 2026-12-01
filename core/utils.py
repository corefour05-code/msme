"""Small shared helpers: Indian-rupee formatting, EMI maths, tolerant date/amount parsing."""
from __future__ import annotations

import re
from datetime import date, datetime
from difflib import SequenceMatcher


def inr(x, decimals: int = 0, symbol: str = "₹") -> str:
    """Format with Indian digit grouping: 1234567 -> ₹12,34,567."""
    if x is None:
        return "—"
    neg = x < 0
    x = abs(float(x))
    s = f"{x:.{decimals}f}"
    whole, _, frac = s.partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    out = f"{symbol}{whole}" + (f".{frac}" if decimals else "")
    return f"-{out}" if neg else out


def emi(principal: float, annual_rate_pct: float, months: int) -> float:
    """Standard reducing-balance EMI."""
    if months <= 0 or principal <= 0:
        return 0.0
    r = annual_rate_pct / 1200.0
    if r == 0:
        return principal / months
    f = (1 + r) ** months
    return principal * r * f / (f - 1)


def principal_for_emi(emi_amount: float, annual_rate_pct: float, months: int) -> float:
    """Largest principal whose EMI does not exceed emi_amount."""
    if emi_amount <= 0 or months <= 0:
        return 0.0
    r = annual_rate_pct / 1200.0
    if r == 0:
        return emi_amount * months
    return emi_amount * (1 - (1 + r) ** -months) / r


_DATE_FORMATS = [
    "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%y", "%d/%m/%y", "%d.%m.%y",
    "%Y-%m-%d", "%d-%b-%Y", "%d %b %Y", "%d-%b-%y", "%d %b %y", "%d %B %Y",
    "%d-%B-%Y", "%d/%b/%Y", "%d %b, %Y",
]


def parse_date(s) -> date | None:
    if s is None:
        return None
    if isinstance(s, datetime):
        return s.date()
    if isinstance(s, date):
        return s
    s = str(s).strip().replace("Sept", "Sep")
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def parse_amount(s) -> float | None:
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    t = re.sub(r"(?i)(rs\.?|inr|₹|cr|dr)", "", str(s))
    t = t.replace(",", "").replace(" ", "").strip()
    try:
        return float(t)
    except ValueError:
        return None


def month_key(d: date) -> str:
    return d.strftime("%Y-%m")


_NAME_NOISE = {
    "M/S", "MS", "MR", "MRS", "MISS", "SHRI", "SMT", "SRI", "DR", "PVT", "PRIVATE", "LTD",
    "LIMITED", "LLP", "AND", "THE", "&", "PROP", "PROPRIETOR",
}


def _name_tokens(s: str) -> list[str]:
    s = re.sub(r"[^A-Za-z0-9& ]+", " ", (s or "").upper())
    return [t for t in s.split() if t and t not in _NAME_NOISE]


def name_similarity(a: str, b: str) -> float:
    """0..1 similarity tolerant to word order, titles, M/S, Pvt Ltd and OCR typos."""
    ta, tb = _name_tokens(a), _name_tokens(b)
    if not ta or not tb:
        return 0.0
    sa, sb = " ".join(sorted(ta)), " ".join(sorted(tb))
    ratio = SequenceMatcher(None, sa, sb).ratio()
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    if all(any(SequenceMatcher(None, t, u).ratio() >= 0.85 for u in long_) for t in short):
        ratio = max(ratio, 0.9)
    return round(ratio, 3)


def safe_div(a, b, default=0.0):
    try:
        return a / b if b else default
    except Exception:
        return default
