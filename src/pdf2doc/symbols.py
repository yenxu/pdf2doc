"""Character-level knowledge shared by parsing and normalizing."""

from __future__ import annotations

import re

# U+F0xx are Symbol/Wingdings bullets that PDFs expose as private-use characters.
BULLETS = "•▪◦‣●○■□\uf0b7\uf0a7\uf0d8\uf0fc\uf06f"
BULLET = "•"
# Docling reports "•" as a middle dot. That is also the multiplication sign ("N · m"), so it
# counts as a bullet only where it stands alone or first, never inside text.
MIDDLE_DOT = "·"

_GARBLED = re.compile(r"GLYPH<[^>]*>|/g(?:id)?\d+\b|\(cid:\d+\)|[\ue000-\uf8ff\ufffd\x00-\x08]")
_STRONG_MATH = re.compile(r"[∑∏∫√∂∇]")


def is_bullet(text: str) -> bool:
    text = text.strip()
    return len(text) == 1 and text in BULLETS + MIDDLE_DOT


def is_garbled(text: str) -> bool:
    """True when the PDF font gave no usable characters, as symbol fonts often do."""
    return bool(_GARBLED.search(text.translate({ord(b): None for b in BULLETS})))


def has_strong_math(text: str) -> bool:
    return bool(_STRONG_MATH.search(text))


_NOT_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def xml_safe(text: str) -> str:
    """Broken fonts yield control characters that neither HTML nor Word files may hold."""
    return _NOT_XML.sub("", text)
