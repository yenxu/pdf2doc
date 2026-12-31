"""PDF to intermediate model. The only module that knows about Docling."""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from docling_core.types.doc import DoclingDocument
from docling_core.types.doc.document import (
    CodeItem,
    ContentLayer,
    DocItem,
    FormulaItem,
    ListGroup,
    PictureItem,
    ProvenanceItem,
    SectionHeaderItem,
    TableItem,
    TextItem,
    TitleItem,
)
from docling_core.types.doc.document import ListItem as DoclingListItem
from docling_core.types.doc.labels import DocItemLabel

from pdf2doc.errors import ConvertError
from pdf2doc.model import (
    Block,
    Cell,
    Document,
    Figure,
    Formula,
    Furniture,
    Heading,
    ListItem,
    Page,
    Paragraph,
    Part,
    Role,
    Run,
    Runs,
    Script,
    Source,
    Sources,
    Table,
    Word,
)
from pdf2doc.pdf import read_pages
from pdf2doc.symbols import is_garbled

# macOS has text recognition built in; elsewhere Docling uses RapidOCR, which has models too.
_NEEDS_OCR_MODELS = sys.platform != "darwin"
MODEL_COMMAND = "docling-tools models download layout tableformer" + (
    " rapidocr" if _NEEDS_OCR_MODELS else ""
)
_MODEL_FOLDERS = ("*docling-layout*", "*docling-models*")
_ROLES = {
    DocItemLabel.FOOTNOTE: Role.FOOTNOTE,
    DocItemLabel.CODE: Role.CODE,
    DocItemLabel.CAPTION: Role.CAPTION,
}


@dataclass(frozen=True)
class Parsed:
    document: Document
    raw: Callable[[], dict[str, Any]]  # lazy: a large export that only --debug needs


class DoclingParser:
    """Keeps the loaded models between files, since loading them is slow."""

    def __init__(self) -> None:
        self._converters: dict[bool, Any] = {}

    def __call__(self, path: Path) -> Parsed:
        pages = read_pages(path)
        scanned = [p.number for p in pages if p.scanned]
        result = self._converter(ocr=bool(scanned)).convert(path, raises_on_error=False)
        # Not a success, but maybe usable: Docling reports skipped pages this way.
        errors = tuple(f"Docling: {e.error_message}" for e in result.errors)
        if result.status.value not in ("success", "partial_success"):
            raise ConvertError(f"{path.name} could not be parsed. {' '.join(errors)}".strip())
        document = to_document(result.document, pages, path.stem, PdfChars(path))
        if scanned:
            listed = ", ".join(map(str, scanned))
            errors += (f"No text layer on page(s) {listed}: text comes from OCR, please check it.",)
        return Parsed(
            Document(document.title, document.pages, document.blocks, document.warnings + errors),
            result.document.export_to_dict,
        )

    def _converter(self, *, ocr: bool) -> Any:
        if ocr not in self._converters:
            self._converters[ocr] = _build_converter(ocr=ocr)
        return self._converters[ocr]


def _build_converter(*, ocr: bool) -> Any:
    models = _models_dir(ocr=ocr)
    # Set before Docling loads: a conversion must never reach the network.
    os.environ["HF_HUB_OFFLINE"] = "1"
    logging.getLogger("docling").setLevel(logging.ERROR)

    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions(artifacts_path=models, do_ocr=ocr, enable_remote_services=False)
    return DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)},
    )


def _models_dir(*, ocr: bool) -> Path:
    from docling.datamodel.settings import settings

    folder = Path(os.environ.get("DOCLING_ARTIFACTS_PATH") or settings.cache_dir / "models")
    # The folders can exist after a broken download, so look for the weights themselves.
    found = all(any(folder.glob(f"{name}/**/*.safetensors")) for name in _MODEL_FOLDERS)
    if ocr and _NEEDS_OCR_MODELS:
        found = found and (folder / "RapidOcr").is_dir()
    if not found:
        raise ConvertError(
            f"Docling models not found in {folder}. Download them once with: uv run {MODEL_COMMAND}"
        )
    return folder


class PdfChars:
    """Characters of each page with positions, read when first needed."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._pages: dict[int, list[tuple[Any, Source]]] = {}

    def within(self, source: Source) -> list[tuple[Any, Source]]:
        if source.page not in self._pages:
            self._pages[source.page] = self._read(source.page)
        return [
            (char, box)
            for char, box in self._pages[source.page]
            if source.left - 0.5 <= (box.left + box.right) / 2 <= source.right + 0.5
            and source.top - 0.5 <= (box.top + box.bottom) / 2 <= source.bottom + 0.5
        ]

    def _read(self, number: int) -> list[tuple[Any, Source]]:
        from docling.utils.pdf_char_geometry import open_pdf, read_page_chars

        with open_pdf(self._path) as pdf:
            page = read_page_chars(pdf, number - 1)
        height = page.display_size.height
        out = []
        for char in page.chars:
            left, bottom, right, top = page.to_display_frame(
                (char.left, char.bottom, char.right, char.top)
            )
            out.append((char, Source(number, left, height - top, right, height - bottom)))
        return out


def to_document(
    raw: DoclingDocument, pages: tuple[Page, ...], name: str, chars: PdfChars | None = None
) -> Document:
    return _Mapper(raw, chars).document(pages, name)


class _Mapper:
    def __init__(self, raw: DoclingDocument, chars: PdfChars | None) -> None:
        self.raw = raw
        self.chars = chars
        self.warnings: list[str] = []

    def document(self, pages: tuple[Page, ...], name: str) -> Document:
        items = [
            item
            for item, _ in self.raw.iterate_items(
                included_content_layers={ContentLayer.BODY, ContentLayer.FURNITURE}
            )
            if isinstance(item, DocItem)
        ]
        # Captions are listed both on their own and inside the figure or table they belong to.
        owned = {
            ref.cref
            for item in items
            if isinstance(item, TableItem | PictureItem)
            for ref in item.captions
        }
        blocks = [b for i in items if i.self_ref not in owned for b in self._blocks(i)]
        title = next((i.text for i in items if isinstance(i, TitleItem) and i.text), name)
        return Document(title, pages, tuple(blocks), tuple(self.warnings))

    def _blocks(self, item: DocItem) -> list[Block]:
        sources = tuple(self._source(p) for p in item.prov)
        if not sources:
            return []
        if isinstance(item, TableItem):
            return [self._table(item, sources)]
        if isinstance(item, PictureItem):
            return [Figure(tuple(Part(s) for s in sources), self._caption(item))]
        if not isinstance(item, TextItem):
            return []
        if isinstance(item, FormulaItem):
            return [Formula(item.text or item.orig, sources)]
        if not item.text.strip():
            return []
        if item.content_layer == ContentLayer.FURNITURE:
            return [Furniture(item.text, sources)]
        runs = self._runs(item.text, sources)
        if isinstance(item, TitleItem):
            return [Heading(runs, sources, level=0)]
        if isinstance(item, SectionHeaderItem):
            return [Heading(runs, sources)]
        words = self._words(item.text, sources)
        if isinstance(item, DoclingListItem):
            marker = item.marker if item.marker not in ("", "-") else "•"
            return [ListItem(runs, sources, marker, self._depth(item), words)]
        if isinstance(item, CodeItem):
            return [Paragraph((Run(item.text),), sources, Role.CODE)]
        return [Paragraph(runs, sources, _ROLES.get(item.label, Role.BODY), words)]

    def _table(self, item: TableItem, sources: Sources) -> Block:
        if not item.data.table_cells:
            page = sources[0].page
            self.warnings.append(f"Table on page {page} has no readable cells; shown as an image.")
            return Figure(tuple(Part(s) for s in sources), self._caption(item))
        cells = []
        for c in item.data.table_cells:
            source = None
            if c.bbox:
                box = c.bbox.to_top_left_origin(self._height(sources[0].page))
                source = Source(sources[0].page, box.l, box.t, box.r, box.b)
            cells.append(
                Cell(
                    c.start_row_offset_idx,
                    c.start_col_offset_idx,
                    self._runs(c.text, (source,) if source else ()),
                    c.end_row_offset_idx - c.start_row_offset_idx,
                    c.end_col_offset_idx - c.start_col_offset_idx,
                    c.column_header,
                    source,
                )
            )
        return Table(
            tuple(cells),
            item.data.num_rows,
            item.data.num_cols,
            sources,
            self._caption(item),
            item.label == DocItemLabel.DOCUMENT_INDEX,
        )

    def _caption(self, item: TableItem | PictureItem) -> Runs:
        runs: list[Run] = []
        for ref in item.captions:
            caption = ref.resolve(self.raw)
            if runs:
                runs.append(Run(" "))
            runs += self._runs(caption.text, tuple(self._source(p) for p in caption.prov))
        return tuple(runs)

    def _depth(self, item: DocItem) -> int:
        depth, parent = -1, item.parent
        while parent is not None:
            node = parent.resolve(self.raw)
            depth += isinstance(node, ListGroup)
            parent = node.parent
        return max(depth, 0)

    def _runs(self, text: str, sources: Sources) -> Runs:
        """Recover sub/superscripts, which Docling's plain text has lost.

        Docling has an option for this, but it skips headings, captions and table cells. Its
        underlying function works on any text, so use that for all of them.
        """
        if not text:
            return ()
        if self.chars is None or not sources:
            return (Run(text),)
        from docling.utils.script_position import script_runs

        found = script_runs(text, [c for s in sources for c, _ in self.chars.within(s)])
        # The function drops false spaces around scripts ("H 2 O"), but must not lose letters.
        if not found or _solid("".join(r.text for r in found)) != _solid(text):
            return (Run(text),)
        names = {"sub": Script.SUB, "super": Script.SUPER}
        return tuple(Run(r.text, names.get(r.script.value, Script.BASE)) for r in found)

    def _words(self, text: str, sources: Sources) -> tuple[Word, ...]:
        # Only unreadable text needs positions; for the rest they would waste memory.
        if self.chars is None or not is_garbled(text):
            return ()
        words: list[Word] = []
        for s in sources:
            fresh = True
            for char, box in self.chars.within(s):
                if not char.text.strip():
                    fresh = True
                    continue
                last = words[-1] if words else None
                # PDFs may leave out the space at a line end, so a jump also starts a word.
                if fresh or last is None or box.left < last.source.left:
                    words.append(Word(char.text, box))
                else:
                    words[-1] = Word(last.text + char.text, _union(last.source, box))
                fresh = False
        return tuple(words)

    def _source(self, prov: ProvenanceItem) -> Source:
        box = prov.bbox.to_top_left_origin(self._height(prov.page_no))
        return Source(prov.page_no, box.l, box.t, box.r, box.b)

    def _height(self, page: int) -> float:
        return self.raw.pages[page].size.height


def _solid(text: str) -> str:
    return "".join(text.split())


def _union(a: Source, b: Source) -> Source:
    return Source(
        a.page,
        min(a.left, b.left),
        min(a.top, b.top),
        max(a.right, b.right),
        max(a.bottom, b.bottom),
    )
