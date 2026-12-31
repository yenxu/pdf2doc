"""Mapping from Docling's document type, using documents built by hand."""

import pytest
from docling_core.types.doc import BoundingBox, DoclingDocument, ProvenanceItem, Size
from docling_core.types.doc.document import ContentLayer, TableCell, TableData
from docling_core.types.doc.labels import DocItemLabel

from pdf2doc import parse
from pdf2doc.errors import ConvertError
from pdf2doc.model import Figure, Furniture, ListItem, Page, Run, Script, Table, plain
from pdf2doc.parse import PdfChars, to_document

PAGES = tuple(Page(n, 595, 842) for n in range(1, 5))


@pytest.fixture
def raw():
    d = DoclingDocument(name="x")
    for n in range(1, 5):
        d.add_page(page_no=n, size=Size(width=595.28, height=841.89))
    return d


def prov(page, left, top, right, bottom, text=""):
    # Docling measures from the bottom of the page for PDF text.
    box = BoundingBox(l=left, r=right, t=841.89 - top, b=841.89 - bottom, coord_origin="BOTTOMLEFT")
    return ProvenanceItem(page_no=page, bbox=box, charspan=(0, len(text)))


def convert(raw, chars=None):
    return to_document(raw, PAGES, "name", chars)


def test_boxes_are_measured_from_the_top(raw):
    raw.add_text(DocItemLabel.TEXT, "Hi", prov=prov(2, 72, 100, 200, 112))
    s = convert(raw).blocks[0].sources[0]
    assert (s.page, *[round(v) for v in s.bbox]) == (2, 72, 100, 200, 112)


def test_scripts_are_recovered_from_the_pdf(raw, sample):
    text = "The emission of CO2 per m2 counts."
    raw.add_text(DocItemLabel.TEXT, text, prov=prov(2, 70, 143, 260, 160))
    out = convert(raw, PdfChars(sample)).blocks[0].runs
    assert out == (
        Run("The emission of CO"), Run("2", Script.SUB),
        Run(" per m"), Run("2", Script.SUPER), Run(" counts."),
    )  # fmt: skip


def test_caption_is_not_also_a_paragraph(raw):
    caption = raw.add_text(DocItemLabel.CAPTION, "Figure 1", prov=prov(3, 200, 530, 300, 542))
    raw.add_picture(caption=caption, prov=prov(3, 150, 390, 430, 520))
    blocks = convert(raw).blocks
    assert [type(b) for b in blocks] == [Figure]
    assert plain(blocks[0].caption) == "Figure 1"


def test_nested_lists_furniture_and_spans(raw):
    outer = raw.add_list_group()
    raw.add_list_item("a", marker="-", parent=outer, prov=prov(2, 80, 100, 90, 110))
    inner = raw.add_list_group(parent=outer)
    raw.add_list_item("b", marker="(i)", parent=inner, prov=prov(2, 90, 115, 99, 125))
    raw.add_text(
        DocItemLabel.PAGE_FOOTER, "12", prov=prov(2, 290, 810, 300, 820),
        content_layer=ContentLayer.FURNITURE,
    )  # fmt: skip
    cell = TableCell(
        text="A", start_row_offset_idx=0, end_row_offset_idx=1,
        start_col_offset_idx=0, end_col_offset_idx=2, col_span=2, column_header=True,
    )  # fmt: skip
    data = TableData(table_cells=[cell], num_rows=1, num_cols=2)
    raw.add_table(data=data, prov=prov(3, 72, 200, 400, 240))
    items = convert(raw).blocks
    lists = [(b.marker, b.depth) for b in items if isinstance(b, ListItem)]
    assert lists == [("•", 0), ("(i)", 1)]
    assert any(isinstance(b, Furniture) for b in items)
    out = next(b for b in items if isinstance(b, Table))
    assert (out.cells[0].colspan, out.cells[0].header) == (2, True)


def test_table_without_cells_falls_back_to_an_image(raw):
    raw.add_table(data=TableData(), prov=prov(3, 72, 200, 400, 240))
    d = convert(raw)
    assert isinstance(d.blocks[0], Figure)
    assert "page 3" in d.warnings[0]


def test_missing_models_say_how_to_get_them(monkeypatch, tmp_path):
    monkeypatch.setenv("DOCLING_ARTIFACTS_PATH", str(tmp_path))
    with pytest.raises(ConvertError, match="docling-tools models download"):
        parse._models_dir(ocr=False)


@pytest.mark.parametrize("needs_models", [True, False])
def test_missing_ocr_models_matter_only_where_they_are_used(monkeypatch, tmp_path, needs_models):
    for name in ("docling-layout-heron", "docling-models"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "model.safetensors").touch()
    monkeypatch.setenv("DOCLING_ARTIFACTS_PATH", str(tmp_path))
    monkeypatch.setattr(parse, "_NEEDS_OCR_MODELS", needs_models)
    assert parse._models_dir(ocr=False) == tmp_path
    if needs_models:
        with pytest.raises(ConvertError, match="models not found"):
            parse._models_dir(ocr=True)
    else:
        assert parse._models_dir(ocr=True) == tmp_path
