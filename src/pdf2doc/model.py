"""Intermediate model: the contract between parsing, normalizing and rendering.

Nothing here knows about Docling, HTML or Word, so either side can be replaced alone.
Everything is frozen, which keeps the normalize steps pure.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from enum import StrEnum


@dataclass(frozen=True)
class Source:
    """Where an element came from: 1-based PDF page and a box in points from the top left."""

    page: int
    left: float
    top: float
    right: float
    bottom: float

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        return (self.left, self.top, self.right, self.bottom)


Sources = tuple[Source, ...]


class Script(StrEnum):
    BASE = "base"
    SUB = "sub"
    SUPER = "super"


@dataclass(frozen=True)
class Run:
    """Text with one script position. With `crop` set, the PDF region is shown instead."""

    text: str
    script: Script = Script.BASE
    crop: Source | None = None


Runs = tuple[Run, ...]


@dataclass(frozen=True)
class Word:
    """A word as positioned in the PDF, used to locate garbled inline formulas."""

    text: str
    source: Source


@dataclass(frozen=True)
class Heading:
    runs: Runs
    sources: Sources
    level: int = 1  # 0 is the document title
    number: str | None = None  # metadata only: `runs` keeps the full printed heading


class Role(StrEnum):
    BODY = "body"
    TOC = "toc"
    FOOTNOTE = "footnote"
    CODE = "code"
    CAPTION = "caption"


@dataclass(frozen=True)
class Paragraph:
    runs: Runs
    sources: Sources
    role: Role = Role.BODY
    words: tuple[Word, ...] = ()


@dataclass(frozen=True)
class ListItem:
    runs: Runs
    sources: Sources
    marker: str = "•"
    depth: int = 0
    words: tuple[Word, ...] = ()


@dataclass(frozen=True)
class Cell:
    row: int
    col: int
    runs: Runs
    rowspan: int = 1
    colspan: int = 1
    header: bool = False
    source: Source | None = None


@dataclass(frozen=True)
class Table:
    cells: tuple[Cell, ...]
    rows: int
    cols: int
    sources: Sources
    caption: Runs = ()
    is_toc: bool = False


@dataclass(frozen=True)
class Part:
    """One image of a figure, with its own label such as "(a) Front view"."""

    source: Source
    label: Runs = ()


@dataclass(frozen=True)
class Figure:
    parts: tuple[Part, ...]
    caption: Runs = ()
    caption_above: bool = False

    @property
    def sources(self) -> Sources:
        return tuple(p.source for p in self.parts)


@dataclass(frozen=True)
class Formula:
    text: str
    sources: Sources


@dataclass(frozen=True)
class Furniture:
    """Running header or footer. Only used to find the printed page number."""

    text: str
    sources: Sources


Block = Heading | Paragraph | ListItem | Table | Figure | Formula | Furniture


@dataclass(frozen=True)
class Page:
    number: int
    width: float
    height: float
    printed: str | None = None
    scanned: bool = False


@dataclass(frozen=True)
class Document:
    title: str
    pages: tuple[Page, ...]
    blocks: tuple[Block, ...]
    warnings: tuple[str, ...] = field(default=())

    def printed_page(self, number: int) -> str | None:
        return next((p.printed for p in self.pages if p.number == number), None)


def plain(runs: Iterable[Run]) -> str:
    return "".join(r.text for r in runs)


def text_of(block: Block) -> str:
    match block:
        case Heading() | Paragraph() | ListItem():
            return plain(block.runs)
        case Formula() | Furniture():
            return block.text
        case Figure() | Table():
            return plain(block.caption)


def slice_runs(runs: Runs, start: int, end: int | None = None) -> Runs:
    """Cut by offsets in the plain text, so text rules never lose sub/superscripts."""
    end = len(plain(runs)) if end is None else end
    out: list[Run] = []
    pos = 0
    for run in runs:
        text = run.text[max(0, start - pos) : max(0, end - pos)]
        # A formula over several lines has its text on the first crop only.
        extra_crop = run.crop and not run.text and start < pos <= end
        if text or extra_crop:
            out.append(Run(text, run.script, run.crop))
        pos += len(run.text)
    return tuple(out)


def strip_runs(runs: Runs) -> Runs:
    text = plain(runs)
    lead = len(text) - len(text.lstrip())
    return slice_runs(runs, lead, len(text.rstrip()))


def crops(doc: Document) -> Iterator[Source]:
    """Every PDF region a renderer needs as an image, in reading order."""
    for block in doc.blocks:
        match block:
            case Figure() | Formula():
                yield from block.sources
            case Table():
                for cell in block.cells:
                    yield from (r.crop for r in cell.runs if r.crop)
            case Heading() | Paragraph() | ListItem():
                yield from (r.crop for r in block.runs if r.crop)


def element_id(index: int) -> str:
    """Shared by the HTML ids, Word bookmarks and report.json, so they can be matched."""
    return f"e{index}"
