"""The report next to each output: what was found, what to check, where it came from."""

from __future__ import annotations

from collections import Counter
from typing import Any

from pdf2doc.model import Document, Figure, Formula, Table, element_id


def build_report(doc: Document, *, source: str, output: str, elapsed: float) -> dict[str, Any]:
    counts = Counter(type(b).__name__.lower() for b in doc.blocks)
    return {
        "source": source,
        "output": output,
        "elapsed_seconds": round(elapsed, 2),
        "counts": dict(sorted(counts.items())),
        "warnings": list(doc.warnings),
        "pages": [
            {"page": p.number, "printed_page": p.printed, "ocr": p.scanned} for p in doc.pages
        ],
        "elements": [
            {
                "id": element_id(i),
                "type": type(b).__name__.lower(),
                "sources": [
                    {"page": s.page, "bbox": [round(v, 1) for v in s.bbox]} for s in b.sources
                ],
            }
            for i, b in enumerate(doc.blocks)
        ],
    }


def image_only(doc: Document) -> bool:
    """True when no text was found, which almost always means that something went wrong."""
    return all(isinstance(b, Figure | Formula | Table) for b in doc.blocks)
