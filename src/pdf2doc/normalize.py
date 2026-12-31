"""Our own fixes to the parsed document. Pure functions: Document in, Document out."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import replace

from pdf2doc.figures import attach_captions, group_multipart
from pdf2doc.formulas import crop_formulas
from pdf2doc.model import (
    Block,
    Document,
    Furniture,
    Heading,
    ListItem,
    Paragraph,
    Role,
    Run,
    Runs,
    Source,
    Table,
    plain,
    slice_runs,
    strip_runs,
    text_of,
)
from pdf2doc.numbering import heading_number, looks_like_address
from pdf2doc.symbols import BULLET, BULLETS, MIDDLE_DOT, is_bullet
from pdf2doc.tables import fill_gaps, fold_bullet_columns, join_split_tables


def normalize(doc: Document, *, keep_toc: bool = False) -> Document:
    """Run every fix. The order matters where a comment says so."""
    # Margins first: a footer between two halves of a table or list would hide the link.
    doc = remove_furniture(doc)
    # Before headings, or contents lines would take part in numbering and deduplication.
    doc = handle_toc(doc, keep=keep_toc)
    doc = restore_change_markers(doc)
    # Captions before joining tables: "Table 1 (continued)" stands between the halves.
    doc = attach_captions(doc)
    doc = group_multipart(doc)
    doc = fold_bullet_columns(doc)
    doc = join_split_tables(doc)
    # Last of the table steps, which rely on gaps being visible as missing cells.
    doc = fill_gaps(doc)
    # Before splitting lists: word positions belong to the paragraph as the PDF has it.
    doc = crop_formulas(doc)
    doc = split_bullets(doc)
    return fix_headings(doc)


# --- Running headers, footers and page numbers

_MARGIN = 0.08
_ROMAN = r"[ivxlc]+"
_BARE_PAGE = re.compile(
    rf"^(?:page\s+)?[-–—\s]*(?P<page>\d{{1,4}}|{_ROMAN})[-–—\s]*(?:(?:of|/)\s*\d+)?$", re.I
)
_EDGE_PAGE = re.compile(rf"^(?P<first>\d{{1,4}}|{_ROMAN})\s|\s(?P<last>\d{{1,4}}|{_ROMAN})$")


def remove_furniture(doc: Document) -> Document:
    height = {p.number: p.height for p in doc.pages}

    def in_margin(block: Block) -> bool:
        if not isinstance(block, Heading | Paragraph) or len(block.sources) != 1:
            return False
        s = block.sources[0]
        return s.bottom < _MARGIN * height[s.page] or s.top > (1 - _MARGIN) * height[s.page]

    # Page numbers differ between pages, so compare the text with its digits masked.
    pages_with: dict[str, set[int]] = defaultdict(set)
    for b in doc.blocks:
        if in_margin(b):
            pages_with[_masked(b)].add(b.sources[0].page)

    def is_furniture(block: Block) -> bool:
        if isinstance(block, Furniture):
            return True
        if not in_margin(block):
            return False
        # Three pages, because a title or clause can by chance stand at the top of two.
        return bool(_BARE_PAGE.match(text_of(block))) or len(pages_with[_masked(block)]) >= 3

    furniture = [b for b in doc.blocks if is_furniture(b)]
    printed = _printed_pages(furniture)
    return replace(
        doc,
        pages=tuple(replace(p, printed=printed.get(p.number, p.printed)) for p in doc.pages),
        blocks=tuple(b for b in doc.blocks if not is_furniture(b)),
    )


def _masked(block: Block) -> str:
    return re.sub(r"\d+", "#", text_of(block).strip().lower())


def _printed_pages(furniture: list[Block]) -> dict[int, str]:
    exact: dict[int, str] = {}
    loose: dict[int, list[str]] = defaultdict(list)
    for b in furniture:
        if not b.sources:
            continue
        page, text = b.sources[0].page, text_of(b).strip()
        if m := _BARE_PAGE.match(text):
            exact.setdefault(page, m["page"])
        else:
            loose[page] += [m["first"] or m["last"] for m in _EDGE_PAGE.finditer(text)]

    # A number at the edge of a footer may be a year or a standard's number. The page number
    # is the one that follows the physical pages at a constant distance.
    offsets = Counter(
        int(c) - page for page, found in loose.items() for c in set(found) if c.isdigit()
    )
    if offsets:
        offset, votes = offsets.most_common(1)[0]
        if votes >= 2:
            for page, found in loose.items():
                if str(page + offset) in found:
                    exact.setdefault(page, str(page + offset))
    return exact


# --- Table of contents

_LEADER = r"(?:(?:\.\s?){4,}|…{2,}|(?:…\s?\.*\s?){2,}|_{4,}|·{4,})"
_TOC_LINE = re.compile(rf"{_LEADER}\s*(?:\d{{1,4}}|{_ROMAN}|[A-Z]-?\d+)?\s*$")
_TOC_TITLE = re.compile(r"^(table of\s+)?contents( page)?$|^index$", re.I)


def handle_toc(doc: Document, *, keep: bool) -> Document:
    flags = [_is_toc(b) for b in doc.blocks]
    # An entry too long for one line leaves its first line without dots. Such a line sits
    # directly between entries; the first of a page has the contents title above instead.
    entries = set(i for i, f in enumerate(flags) if f)
    for i, b in enumerate(doc.blocks):
        if i in entries or not isinstance(b, Heading | Paragraph) or i + 1 not in entries:
            continue
        if i - 1 in entries and _same_page(b, doc.blocks[i - 1], doc.blocks[i + 1]):
            flags[i] = True

    if not any(flags):
        return doc
    out: list[Block] = []
    for i, b in enumerate(doc.blocks):
        if not flags[i]:
            title_of_toc = _TOC_TITLE.match(text_of(b).strip()) and any(flags[i + 1 : i + 2])
            if keep or not title_of_toc:
                out.append(b)
        elif keep:
            is_text = isinstance(b, Heading | Paragraph | ListItem)
            out.append(Paragraph(b.runs, b.sources, Role.TOC) if is_text else b)  # type: ignore[union-attr]
    return replace(doc, blocks=tuple(out))


def _is_toc(block: Block) -> bool:
    if isinstance(block, Table):
        if block.is_toc:
            return True
        rows: dict[int, str] = defaultdict(str)
        for c in block.cells:
            rows[c.row] += " " + plain(c.runs)
        hits = sum(bool(_TOC_LINE.search(t)) for t in rows.values())
        return hits > 0 and hits * 2 >= len(rows)
    if isinstance(block, Heading | Paragraph | ListItem):
        return bool(_TOC_LINE.search(text_of(block)))
    return False


def _same_page(*blocks: Block) -> bool:
    return len({s.page for b in blocks for s in b.sources}) == 1


# --- Change markers such as ►M3 … ◄

_CHANGE_MARKER = re.compile(r"^(?:►\s*[A-Z]\d*|[MBCA]\d+|►)$")


def restore_change_markers(doc: Document) -> Document:
    """The arrow looks like a bullet to a layout model, which then cuts it off the text."""

    def fix(b: Block) -> Block:
        if isinstance(b, ListItem) and _CHANGE_MARKER.match(b.marker.strip()):
            return Paragraph((Run(b.marker.strip() + " "), *b.runs), b.sources, words=b.words)
        if isinstance(b, Heading) and _CHANGE_MARKER.match(text_of(b).strip()):
            return Paragraph(b.runs, b.sources)
        return b

    return replace(doc, blocks=tuple(fix(b) for b in doc.blocks))


# --- Lists

_BULLET_AT = re.compile(rf"(?:^|(?<=\s))[{BULLETS}](?=\s)")
_MARK_START = re.compile(rf"^([-–—{MIDDLE_DOT}])\s+(?=\S)")


def split_bullets(doc: Document) -> Document:
    out: list[Block] = []
    for b in doc.blocks:
        if isinstance(b, ListItem) or (isinstance(b, Paragraph) and b.role is Role.BODY):
            out += _split_item(b)
        else:
            out.append(b)
    return replace(doc, blocks=tuple(out))


def _split_item(block: Paragraph | ListItem) -> list[Block]:
    text = plain(block.runs)
    depth = block.depth if isinstance(block, ListItem) else 0
    if isinstance(block, ListItem) and is_bullet(block.marker):
        block = replace(block, marker=BULLET)
    if isinstance(block, Paragraph) and (m := _MARK_START.match(text)):
        runs = slice_runs(block.runs, m.end())
        marker = BULLET if is_bullet(m[1]) else m[1]
        return [ListItem(runs, block.sources, marker, words=block.words)]
    marks = [m.start() for m in _BULLET_AT.finditer(text)]
    if not marks:
        return [block]
    head = strip_runs(slice_runs(block.runs, 0, marks[0]))
    out: list[Block] = [replace(block, runs=head)] if head else []
    for start, end in zip(marks, [*marks[1:], len(text)], strict=True):
        runs = strip_runs(slice_runs(block.runs, start + 1, end))
        if runs:
            out.append(ListItem(runs, block.sources, BULLET, depth, block.words))
    return out


# --- Headings

_MAX_HEADING_WORDS = 14
# Front and back matter that stays at the top level wherever it stands.
_TOP_LEVEL = re.compile(
    r"^(foreword|introduction|preface|bibliography|references|abstract|summary|"
    r"(table of )?contents|index|glossary|acknowledge?ments)\b",
    re.I,
)


def fix_headings(doc: Document) -> Document:
    out: list[Block] = []
    current = 0
    for b in _join_split_numbers(doc.blocks):
        b = _classify(b)
        if isinstance(b, Heading):
            if out and _is_repeat(out, b):
                continue
            if b.level > 0:
                if b.number:
                    current = b.level
                elif current and not _TOP_LEVEL.match(text_of(b).strip()):
                    b = replace(b, level=min(current + 1, 6))
        elif isinstance(b, Paragraph) and out and _is_repeat(out, b):
            continue
        out.append(b)
    return replace(doc, blocks=tuple(out))


def _join_split_numbers(blocks: tuple[Block, ...]) -> list[Block]:
    """Join "4.2" and "Loads" when a wide gap made the parser see two blocks on one line."""
    out: list[Block] = []
    for b in blocks:
        prev = out[-1] if out else None
        if (
            isinstance(prev, Heading | Paragraph)
            and isinstance(b, Heading)
            and (n := heading_number(text_of(prev)))
            and not n.title
            and _same_line(prev.sources[-1], b.sources[0])
        ):
            runs: Runs = (*strip_runs(prev.runs), Run(" "), *b.runs)
            out[-1] = Heading(runs, prev.sources + b.sources, b.level)
        else:
            out.append(b)
    return out


def _same_line(a: Source, b: Source) -> bool:
    overlap = min(a.bottom, b.bottom) - max(a.top, b.top)
    return a.page == b.page and overlap > 0.5 * min(a.bottom - a.top, b.bottom - b.top)


def _classify(b: Block) -> Block:
    if isinstance(b, Heading):
        text = text_of(b)
        if b.level == 0:
            return b
        if looks_like_address(text):
            return Paragraph(b.runs, b.sources)
        n = heading_number(text)
        return replace(b, number=n.number, level=min(n.level, 6)) if n else b
    if isinstance(b, Paragraph) and b.role is Role.BODY:
        text = text_of(b).strip()
        n = heading_number(text)
        # Only dotted numbers and annexes: "4 Bolts" in running text is too often a quantity.
        # Numbered clauses are full sentences, so end punctuation rules a heading out.
        if (
            n
            and n.title
            and not n.number.isdigit()
            and len(text.split()) <= _MAX_HEADING_WORDS
            and text[-1] not in ".;:,"
        ):
            return Heading(b.runs, b.sources, min(n.level, 6), n.number)
    return b


def _is_repeat(out: list[Block], b: Heading | Paragraph) -> bool:
    """The same heading reported twice for one spot, e.g. once as title and once as text."""
    prev = out[-1]
    return (
        isinstance(prev, Heading)
        and text_of(prev).split() == text_of(b).split()
        and _same_line(prev.sources[0], b.sources[0])
    )
