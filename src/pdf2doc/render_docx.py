"""Intermediate model to a Word file."""

from __future__ import annotations

import io
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import docx
from docx.enum.section import WD_ORIENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

from pdf2doc.model import (
    Document,
    Figure,
    Formula,
    Heading,
    ListItem,
    Paragraph,
    Role,
    Runs,
    Script,
    Source,
    Table,
    element_id,
)
from pdf2doc.pdf import Crop
from pdf2doc.symbols import BULLET, xml_safe

_INDENT = 18.0  # points per list level
_LIST_STYLES = ("List Bullet", "List Bullet 2", "List Bullet 3")


def render_docx(doc: Document, crops: Mapping[Source, Crop], target: Path) -> None:
    _Writer(doc, crops).write().save(str(target))


class _Writer:
    def __init__(self, doc: Document, crops: Mapping[Source, Crop]) -> None:
        self.doc = doc
        self.crops = crops
        self.out: Any = docx.Document()
        self.out.core_properties.title = xml_safe(doc.title)[:255]
        self.width = self._page_setup()

    def write(self) -> Any:
        for index, block in enumerate(self.doc.blocks):
            anchor = self._block(block)
            if anchor is not None:
                _bookmark(anchor, index)
        return self.out

    def _page_setup(self) -> float:
        section = self.out.sections[0]
        if self.doc.pages:
            # Same paper as the PDF, so wide tables get the room they had there.
            page = self.doc.pages[0]
            section.page_width, section.page_height = Pt(page.width), Pt(page.height)
            if page.width > page.height:
                section.orientation = WD_ORIENT.LANDSCAPE
        margin = Pt(56)
        section.left_margin = section.right_margin = margin
        return float((section.page_width - 2 * margin) / Pt(1))

    def _block(self, block: Any) -> Any:
        """Add one block and return the paragraph that carries its bookmark."""
        match block:
            case Heading():
                p = self.out.add_heading(level=block.level)
                self._runs(p, block.runs)
            case ListItem():
                p = self._list_item(block)
            case Paragraph():
                p = self.out.add_paragraph()
                self._runs(p, block.runs)
                if block.role is Role.CODE:
                    for run in p.runs:
                        run.font.name = "Courier New"
                elif block.role is Role.FOOTNOTE:
                    for run in p.runs:
                        run.font.size = Pt(9)
            case Formula():
                p = self.out.add_paragraph()
                for source in block.sources:
                    self._image(p, source, block.text)
            case Figure():
                return self._figure(block)
            case Table():
                return self._table(block)
            case _:
                return None
        return p

    def _runs(self, paragraph: Any, runs: Runs, max_width: float | None = None) -> None:
        for r in runs:
            if r.crop:
                self._image(paragraph, r.crop, r.text, max_width)
                continue
            # python-docx turns "\n" into a line break.
            run = paragraph.add_run(xml_safe(r.text))
            if r.script is Script.SUB:
                run.font.subscript = True
            elif r.script is Script.SUPER:
                run.font.superscript = True

    def _image(
        self, paragraph: Any, source: Source, text: str, max_width: float | None = None
    ) -> None:
        crop = self.crops.get(source)
        if crop is None:
            paragraph.add_run(xml_safe(text))
            return
        width = min(crop.width, max_width or self.width)
        paragraph.add_run().add_picture(io.BytesIO(crop.png), width=Pt(width))

    def _list_item(self, item: ListItem) -> Any:
        if item.marker == BULLET:
            level = min(item.depth, len(_LIST_STYLES) - 1)
            p = self.out.add_paragraph(style=_LIST_STYLES[level])
        else:
            # Printed markers such as "(a)" or "4." are references, so Word must not renumber.
            p = self.out.add_paragraph()
            p.paragraph_format.left_indent = Pt(_INDENT * (item.depth + 1.5))
            p.paragraph_format.first_line_indent = Pt(-_INDENT * 1.5)
            p.add_run(f"{xml_safe(item.marker)}\t")
        self._runs(p, item.runs)
        return p

    def _caption(self, runs: Runs, *, keep_with_next: bool) -> Any:
        p = self.out.add_paragraph(style="Caption")
        p.paragraph_format.keep_with_next = keep_with_next
        self._runs(p, runs)
        return p

    def _figure(self, figure: Figure) -> Any:
        first = None
        if figure.caption and figure.caption_above:
            first = self._caption(figure.caption, keep_with_next=True)
        for part in figure.parts:
            p = self.out.add_paragraph()
            p.paragraph_format.keep_with_next = bool(part.label or figure.caption)
            self._image(p, part.source, f"[Figure on page {part.source.page}]")
            first = first or p
            if part.label:
                self._runs(self.out.add_paragraph(), part.label)
        if figure.caption and not figure.caption_above:
            self._caption(figure.caption, keep_with_next=False)
        return first

    def _table(self, table: Table) -> Any:
        first = self._caption(table.caption, keep_with_next=True) if table.caption else None
        grid = self.out.add_table(rows=table.rows, cols=table.cols, style="Table Grid")
        header_rows = {c.row for c in table.cells if c.header}
        for c in table.cells:
            cell = grid.cell(c.row, c.col)
            if c.rowspan > 1 or c.colspan > 1:
                cell = cell.merge(grid.cell(c.row + c.rowspan - 1, c.col + c.colspan - 1))
            p = cell.paragraphs[0]
            self._runs(p, c.runs, max_width=self.width * c.colspan / table.cols - 12)
            if c.header:
                for run in p.runs:
                    run.font.bold = True
        for row in range(table.rows):
            # Word repeats header rows only when they are the first ones, without a gap.
            if row not in header_rows:
                break
            _repeat_header(grid.rows[row])
        # Two tables in a row would melt into one without a paragraph between them.
        self.out.add_paragraph()
        return first or grid.cell(0, 0).paragraphs[0]


def _repeat_header(row: Any) -> None:
    element = OxmlElement("w:tblHeader")
    element.set(qn("w:val"), "true")
    row._tr.get_or_add_trPr().append(element)


def _bookmark(paragraph: Any, index: int) -> None:
    start, end = OxmlElement("w:bookmarkStart"), OxmlElement("w:bookmarkEnd")
    for element in (start, end):
        element.set(qn("w:id"), str(index))
    start.set(qn("w:name"), element_id(index))
    # Paragraph properties must stay the first child, or Word calls the file damaged.
    properties = paragraph._p.pPr
    if properties is not None:
        properties.addnext(start)
    else:
        paragraph._p.insert(0, start)
    paragraph._p.append(end)
