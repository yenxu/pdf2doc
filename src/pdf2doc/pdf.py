"""Direct access to the PDF, for what Docling does not provide.

Uses PDFium only: page text check, character positions and image crops.
"""

from __future__ import annotations

import io
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from pdf2doc.errors import ConvertError
from pdf2doc.model import Page, Source

# 216 dpi: sharp in print, and still small enough to keep in memory page by page.
_SCALE = 3.0
_PADDING = 2.0
# Scans often carry a stamped page number, so a few characters do not make a text layer.
_MIN_CHARS = 10


@dataclass(frozen=True)
class Crop:
    png: bytes
    width: float  # points
    height: float


def read_pages(path: Path) -> tuple[Page, ...]:
    with _open(path) as pdf:
        pages = []
        for index in range(len(pdf)):
            page = pdf[index]
            width, height = page.get_size()
            pages.append(Page(index + 1, width, height, scanned=_is_scanned(page)))
        return tuple(pages)


def render_crops(path: Path, sources: Iterable[Source]) -> dict[Source, Crop]:
    by_page: dict[int, list[Source]] = {}
    for s in sources:
        by_page.setdefault(s.page, []).append(s)
    out: dict[Source, Crop] = {}
    with _open(path) as pdf:
        for number, wanted in sorted(by_page.items()):
            # Whole page once, then cut: cheaper than a render per formula.
            image = pdf[number - 1].render(scale=_SCALE).to_pil()
            for s in wanted:
                box = (
                    max(0, int((s.left - _PADDING) * _SCALE)),
                    max(0, int((s.top - _PADDING) * _SCALE)),
                    min(image.width, int((s.right + _PADDING) * _SCALE) + 1),
                    min(image.height, int((s.bottom + _PADDING) * _SCALE) + 1),
                )
                if box[0] >= box[2] or box[1] >= box[3]:
                    continue
                part = image.crop(box)
                buffer = io.BytesIO()
                part.save(buffer, "PNG", optimize=True)
                out[s] = Crop(buffer.getvalue(), part.width / _SCALE, part.height / _SCALE)
    return out


def _open(path: Path) -> pdfium.PdfDocument:
    try:
        return pdfium.PdfDocument(path)
    except pdfium.PdfiumError as exc:
        reason = "is password protected" if "password" in str(exc).lower() else "is not a valid PDF"
        raise ConvertError(f"{path.name} {reason}.") from exc


def _is_scanned(page: pdfium.PdfPage) -> bool:
    text = page.get_textpage().get_text_range()
    if sum(not c.isspace() for c in text) >= _MIN_CHARS:
        return False
    # An empty page has no text either, but there is nothing on it to recognize.
    return any(True for _ in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE], max_depth=5))
