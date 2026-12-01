"""Real identifier validation used by the Document and Compliance agents.

* Aadhaar  – 12 digits, first digit 2-9, Verhoeff checksum.
* PAN      – AAAAA9999A pattern with valid 4th-character entity code.
* GSTIN    – 15 characters, embedded PAN, mod-36 checksum.
"""
from __future__ import annotations

import re

PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
GSTIN_RE = re.compile(r"\b[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
AADHAAR_RE = re.compile(r"\b([2-9]\d{3})[\s-]?(\d{4})[\s-]?(\d{4})\b")

_PAN_ENTITY = {
    "A": "Association of Persons", "B": "Body of Individuals", "C": "Company",
    "F": "Firm / LLP", "G": "Government", "H": "Hindu Undivided Family",
    "L": "Local Authority", "J": "Artificial Juridical Person", "P": "Individual",
    "T": "Trust",
}

_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6], [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4], [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2], [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]
_INV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]


def verhoeff_valid(number: str) -> bool:
    if not number.isdigit():
        return False
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def verhoeff_check_digit(number: str) -> int:
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _D[c][_P[(i + 1) % 8][int(ch)]]
    return _INV[c]


def valid_aadhaar(number: str) -> bool:
    n = re.sub(r"\D", "", number or "")
    return len(n) == 12 and n[0] in "23456789" and verhoeff_valid(n)


def valid_pan(pan: str) -> bool:
    pan = (pan or "").upper()
    return bool(re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", pan)) and pan[3] in _PAN_ENTITY


def pan_entity(pan: str) -> str:
    return _PAN_ENTITY.get((pan or " ")[3:4].upper(), "Unknown")


_GST_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_check_char(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        v = _GST_CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += v // 36 + v % 36
    return _GST_CHARS[(36 - total % 36) % 36]


def valid_gstin(gstin: str) -> bool:
    g = (gstin or "").upper()
    if not re.fullmatch(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]", g):
        return False
    return gstin_check_char(g[:14]) == g[14] and valid_pan(g[2:12])


def pan_from_gstin(gstin: str) -> str:
    return (gstin or "")[2:12].upper()


def make_gstin(state_code: str, pan: str, entity: str = "1") -> str:
    """Build a checksum-correct GSTIN (used only by the sample-document generator)."""
    base = f"{state_code}{pan}{entity}Z"
    return base + gstin_check_char(base)


def make_aadhaar(first11: str) -> str:
    return first11 + str(verhoeff_check_digit(first11))
