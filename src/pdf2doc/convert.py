"""One PDF through all steps."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING

from pdf2doc.model import crops
from pdf2doc.normalize import normalize
from pdf2doc.pdf import render_crops
from pdf2doc.render_docx import render_docx
from pdf2doc.render_html import render_html
from pdf2doc.report import build_report, image_only

if TYPE_CHECKING:
    from pdf2doc.parse import Parsed

Parser = Callable[[Path], "Parsed"]


class Format(StrEnum):
    HTML = "html"
    DOCX = "docx"


_RENDERERS = {Format.HTML: render_html, Format.DOCX: render_docx}


def convert_file(
    path: Path,
    to: Format,
    out: Path,
    parser: Parser,
    *,
    keep_toc: bool = False,
    debug: bool = False,
) -> tuple[Path, list[str]]:
    """Return the written file and the warnings."""
    started = time.monotonic()
    parsed = parser(path)
    out.mkdir(parents=True, exist_ok=True)
    if debug:
        # Before our own steps, so the dump exists when one of them is what fails.
        _write_json(out / f"{path.stem}.docling.json", parsed.raw())
    doc = normalize(parsed.document, keep_toc=keep_toc)
    target = out / f"{path.stem}.{to}"
    _RENDERERS[to](doc, render_crops(path, crops(doc)), target)
    report = build_report(
        doc, source=str(path), output=str(target), elapsed=time.monotonic() - started
    )
    if image_only(doc):
        report["warnings"].append("No body text was found in this PDF.")
    # Named after the output, since a folder run writes many reports to one place.
    _write_json(out / f"{path.stem}.report.json", report)
    return target, report["warnings"]


def _write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
