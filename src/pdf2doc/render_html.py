"""Intermediate model to one HTML file plus a folder of images."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from urllib.parse import quote

from jinja2 import Environment, PackageLoader, StrictUndefined
from markupsafe import Markup, escape

from pdf2doc.lists import ListGroup, group_lists
from pdf2doc.model import Block, Cell, Document, Run, Script, Source, Table, element_id
from pdf2doc.pdf import Crop
from pdf2doc.symbols import is_garbled, xml_safe

_TAGS = {Script.SUB: "sub", Script.SUPER: "sup"}


def render_html(doc: Document, crops: Mapping[Source, Crop], target: Path) -> None:
    folder = target.with_name(f"{target.stem}_images")
    names = {s: f"img-{i:03}.png" for i, s in enumerate(crops, start=1)}
    if names:
        folder.mkdir(parents=True, exist_ok=True)
        for source, name in names.items():
            (folder / name).write_bytes(crops[source].png)
    # File names may hold spaces or "#", which a link cannot.
    links = {s: f"{quote(folder.name)}/{name}" for s, name in names.items()}
    target.write_text(to_html(doc, crops, links), encoding="utf-8")


def to_html(doc: Document, crops: Mapping[Source, Crop], links: Mapping[Source, str]) -> str:
    env = Environment(
        loader=PackageLoader("pdf2doc"),
        autoescape=True,
        trim_blocks=True,
        lstrip_blocks=True,
        undefined=StrictUndefined,
    )

    def image(source: Source, alt: str) -> Markup:
        if source not in links:
            return escape(xml_safe(alt))
        return Markup('<img src="{}" alt="{}" style="width:{}pt">').format(
            links[source], xml_safe(alt), round(crops[source].width)
        )

    def one(run: Run) -> Markup:
        if run.crop:
            return image(run.crop, readable(run.text, run.crop))
        text = escape(xml_safe(run.text)).replace("\n", Markup("<br>"))
        tag = _TAGS.get(run.script)
        return Markup(f"<{tag}>{text}</{tag}>") if tag else text

    def trace(index: int, block: Block) -> Markup:
        """Attributes that lead back to the PDF."""
        boxes = ";".join(",".join(f"{v:.0f}" for v in s.bbox) for s in block.sources)
        pages = ",".join(str(p) for p in dict.fromkeys(s.page for s in block.sources))
        out = Markup('id="{}" data-page="{}" data-bbox="{}"').format(
            element_id(index), pages, boxes
        )
        printed = doc.printed_page(block.sources[0].page)
        return out + Markup(' data-printed-page="{}"').format(printed) if printed else out

    env.filters["runs"] = lambda runs: Markup("").join(one(r) for r in runs)
    return env.get_template("document.html.j2").render(
        doc=doc,
        nodes=[_node(n) for n in group_lists(doc.blocks)],
        trace=trace,
        image=image,
        readable=readable,
        rows=_rows,
    )


def readable(text: str, source: Source) -> str:
    """Alternative text for a crop: the formula itself, unless the PDF gave us garbage."""
    text = " ".join(text.split())
    return text if text and not is_garbled(text) else f"Formula on page {source.page}"


def _node(node: tuple[int, Block] | ListGroup) -> dict[str, object]:
    if isinstance(node, ListGroup):
        return {"kind": "List", "items": node.items}
    index, block = node
    return {"kind": type(block).__name__, "index": index, "block": block}


def _rows(table: Table) -> list[list[Cell]]:
    rows: list[list[Cell]] = [[] for _ in range(table.rows)]
    for cell in sorted(table.cells, key=lambda c: (c.row, c.col)):
        rows[cell.row].append(cell)
    return rows
