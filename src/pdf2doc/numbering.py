"""Heading numbers: what counts as one, and which level it gives."""

from __future__ import annotations

import re
from dataclasses import dataclass

# EU consolidated texts wrap amended passages in "►M3 … ◄"; the number sits after the marker.
_MARKER = r"(?:►\s*[A-Z]\d*\s+)?"
_TITLE = r"(?P<title>.*)"

# Two digits at most for a chapter: longer numbers are postal codes, years or quantities.
_NUMERIC = re.compile(rf"^{_MARKER}(?P<num>\d{{1,2}}(?:\.\d{{1,3}})*)\.?(?:\s+{_TITLE})?$")
_ANNEX = re.compile(
    rf"^{_MARKER}(?P<word>annex|appendix)\s+(?P<num>[A-Z]|[IVX]+|\d{{1,2}})(?![\w.])"
    rf"[\s:.—–-]*{_TITLE}$",
    re.IGNORECASE,
)
_ANNEX_SUB = re.compile(rf"^{_MARKER}(?P<num>[A-Z](?:\.\d{{1,3}})+)\.?(?:\s+{_TITLE})?$")

_STREET_FIRST = re.compile(r"^(rue|avenue|boulevard|place|chaussée|via|calle)\s.*\d+\b", re.I)
_STREET_LAST = re.compile(
    r"^\d{1,4}[a-z]?,?\s+(?:[A-Z][\w'’.-]*\s+){1,3}(street|avenue|lane|boulevard|square)\b,?", re.I
)
_POSTAL = re.compile(r"^(?:[A-Z]{1,2}-)?(?P<code>\d{4,5})\s+[A-ZÀ-Þ][\w'’-]*(?:\s+[\w'’-]+){0,3}$")
_YEAR = range(1900, 2100)


@dataclass(frozen=True)
class HeadingNumber:
    number: str
    level: int
    title: str


def heading_number(text: str) -> HeadingNumber | None:
    text = text.strip()
    if m := _ANNEX.match(text):
        # The article "a" would otherwise read as an annex letter ("Annex a table").
        if m["num"].isupper() or m["num"].isdigit():
            return HeadingNumber(f"{m['word'].capitalize()} {m['num']}", 1, _clean(m["title"]))
    for pattern in (_NUMERIC, _ANNEX_SUB):
        if m := pattern.match(text):
            title = _clean(m["title"] or "")
            # Units and values ("3 kg", "100 % load") start in lower case or with a symbol.
            if title and not (title[0].isupper() or title[0] in "(\"“'‘"):
                return None
            return HeadingNumber(m["num"], m["num"].count(".") + 1, title)
    return None


def _clean(title: str) -> str:
    return title.replace("◄", "").strip()


def looks_like_address(text: str) -> bool:
    text = text.strip()
    if _STREET_FIRST.match(text) or _STREET_LAST.match(text):
        return True
    if m := _POSTAL.match(text):
        return int(m["code"]) not in _YEAR or text[0].isalpha()
    return False
