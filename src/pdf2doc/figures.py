"""Captions above or below figures and tables, and figures made of several images."""

from __future__ import annotations

import re
from dataclasses import replace

from pdf2doc.model import (
    Block,
    Document,
    Figure,
    Heading,
    Paragraph,
    Source,
    Table,
    plain,
    text_of,
)

# "Figure 1 shows ..." is a sentence, so a caption needs a separator or a capital after the
# number, or nothing at all.
_REF = r"\s*(?:[A-Z]{1,2}\.?)?\d+(?:[.\-–]\d+)*[a-z]?"
_REST = r"(?:\s*$|\s*[:.—–-]\s*|\s+(?:\(|[A-Z]))"
_FIGURE = re.compile(rf"^(?i:figure|fig\.?){_REF}{_REST}")
_TABLE = re.compile(rf"^(?i:table){_REF}{_REST}")
_PART = re.compile(r"^\(?[a-z]\)(\s|$)")

_MAX_CAPTION_GAP = 60.0
_MAX_PART_GAP = 60.0


def attach_captions(doc: Document) -> Document:
    """Give each loose caption to the nearest figure or table on its page without one."""
    blocks: list[Block | None] = list(doc.blocks)
    candidates = []
    for i, b in enumerate(doc.blocks):
        if not isinstance(b, Heading | Paragraph):
            continue
        text = text_of(b).strip()
        kind = Figure if _FIGURE.match(text) else Table if _TABLE.match(text) else None
        if kind is None:
            continue
        for j, target in enumerate(doc.blocks):
            if isinstance(target, kind) and not target.caption:
                gap = _gap(b.sources[0], target.sources[0])
                if gap is not None and gap <= _MAX_CAPTION_GAP:
                    candidates.append((gap, i, j))

    # Closest pairs first, so a caption between two figures goes to the one it touches.
    used: set[int] = set()
    for _, i, j in sorted(candidates):
        if i in used or j in used:
            continue
        caption, target = doc.blocks[i], doc.blocks[j]
        assert isinstance(caption, Heading | Paragraph)
        if isinstance(target, Figure):
            above = caption.sources[0].top < target.sources[0].top
            blocks[j] = replace(target, caption=caption.runs, caption_above=above)
        elif isinstance(target, Table):
            blocks[j] = replace(target, caption=caption.runs)
        blocks[i] = None
        used |= {i, j}
    return replace(doc, blocks=tuple(b for b in blocks if b is not None))


def group_multipart(doc: Document) -> Document:
    """Merge neighbouring images that share one caption into a single figure."""
    out: list[Block] = []
    for b in doc.blocks:
        if isinstance(b, Paragraph) and out and isinstance(out[-1], Figure):
            fig = out[-1]
            if _PART.match(text_of(b).strip()) and not fig.parts[-1].label:
                last = replace(fig.parts[-1], label=b.runs)
                out[-1] = replace(fig, parts=(*fig.parts[:-1], last))
                continue
        if isinstance(b, Figure) and out and isinstance(out[-1], Figure) and _joins(out[-1], b):
            fig = out[-1]
            owner = fig if fig.caption else b
            out[-1] = replace(owner, parts=fig.parts + b.parts)
            continue
        out.append(b)
    return replace(doc, blocks=tuple(out))


def _joins(a: Figure, b: Figure) -> bool:
    if a.caption and b.caption:
        return False
    gap = _gap(a.sources[-1], b.sources[0])
    if gap is None or gap > _MAX_PART_GAP:
        return False
    # Without a caption or part labels nothing says that the images belong together.
    return bool(a.caption or b.caption or plain(a.parts[-1].label))


def _gap(a: Source, b: Source) -> float | None:
    """Vertical distance between two boxes; zero when they are side by side."""
    if a.page != b.page:
        return None
    return max(0.0, b.top - a.bottom, a.top - b.bottom)
