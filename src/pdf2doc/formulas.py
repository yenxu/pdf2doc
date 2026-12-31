"""Replace formula text that a PDF cannot give us correctly with crops of the page."""

from __future__ import annotations

from dataclasses import replace
from difflib import SequenceMatcher

from pdf2doc.model import (
    Block,
    Cell,
    Document,
    Heading,
    ListItem,
    Paragraph,
    Run,
    Runs,
    Script,
    Source,
    Table,
    Word,
    plain,
    slice_runs,
)
from pdf2doc.symbols import has_strong_math, is_garbled


def crop_formulas(doc: Document) -> Document:
    warnings: list[str] = []

    def fix(b: Block) -> Block:
        if isinstance(b, Table):
            return replace(b, cells=tuple(_fix_cell(c) for c in b.cells))
        if isinstance(b, Heading | Paragraph | ListItem) and is_garbled(plain(b.runs)):
            words = () if isinstance(b, Heading) else b.words
            runs = _crop_words(b.runs, words)
            if runs is None:
                page = b.sources[0].page
                warnings.append(f"Unreadable text on page {page} is shown as an image.")
                runs = tuple(
                    Run(plain(b.runs) if i == 0 else "", crop=s) for i, s in enumerate(b.sources)
                )
            return replace(b, runs=runs)
        return b

    blocks = tuple(fix(b) for b in doc.blocks)
    return replace(doc, blocks=blocks, warnings=doc.warnings + tuple(warnings))


def _fix_cell(cell: Cell) -> Cell:
    text = plain(cell.runs)
    has_script = any(r.script is not Script.BASE for r in cell.runs)
    # An equals sign alone is just a value ("a = 5"); with subscripts it is an equation.
    is_formula = is_garbled(text) or has_strong_math(text) or ("=" in text and has_script)
    if not is_formula or cell.source is None:
        return cell
    return replace(cell, runs=(Run(text, crop=cell.source),))


def _crop_words(runs: Runs, words: tuple[Word, ...]) -> Runs | None:
    """Crop only the unreadable words, located by lining the text up with the PDF words.

    Parser and PDF disagree exactly on the unreadable part, so the readable words around it
    are the anchors.
    """
    text = plain(runs)
    tokens = _tokens(text)
    matcher = SequenceMatcher(
        None, [t for t, _, _ in tokens], [w.text for w in words], autojunk=False
    )
    # Token range and word range of every unreadable stretch.
    spans: list[tuple[int, int, int, int]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        # Some fonts give parser and PDF the same useless characters, so look inside
        # equal stretches too, one token at a time.
        steps = (
            [(i1 + n, i1 + n + 1, j1 + n, j1 + n + 1) for n in range(i2 - i1)]
            if tag == "equal"
            else [(i1, i2, j1, j2)]
        )
        for a1, a2, b1, b2 in steps:
            if not is_garbled(" ".join(t for t, _, _ in tokens[a1:a2])):
                continue
            if b1 == b2:
                return None
            if spans and spans[-1][1] == a1:
                spans[-1] = (spans[-1][0], a2, spans[-1][2], b2)
            else:
                spans.append((a1, a2, b1, b2))
    if not spans:
        return None

    out: list[Run] = []
    pos = 0
    for a1, a2, b1, b2 in spans:
        start, end = tokens[a1][1], tokens[a2 - 1][2]
        out += slice_runs(runs, pos, start)
        for k, box in enumerate(_line_boxes([w.source for w in words[b1:b2]])):
            out.append(Run(text[start:end] if k == 0 else "", crop=box))
        pos = end
    return (*out, *slice_runs(runs, pos))


def _tokens(text: str) -> list[tuple[str, int, int]]:
    out, pos = [], 0
    for word in text.split():
        start = text.index(word, pos)
        pos = start + len(word)
        out.append((word, start, pos))
    return out


def _line_boxes(sources: list[Source]) -> list[Source]:
    """One box per text line: a single box around a wrapped formula would cover other text."""
    lines: list[Source] = []
    for s in sources:
        prev = lines[-1] if lines else None
        if prev and prev.page == s.page and s.left >= prev.left and s.top < prev.bottom:
            lines[-1] = Source(
                s.page, prev.left, min(prev.top, s.top), s.right, max(prev.bottom, s.bottom)
            )
        else:
            lines.append(s)
    return lines
