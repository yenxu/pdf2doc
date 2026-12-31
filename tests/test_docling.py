"""The real models on the fixture PDFs. Run with: uv run pytest -m docling"""

import json

import pytest
from typer.testing import CliRunner

from pdf2doc.cli import app
from pdf2doc.model import Heading, ListItem, Table, plain, text_of
from pdf2doc.normalize import normalize
from pdf2doc.parse import DoclingParser

pytestmark = pytest.mark.docling


@pytest.fixture(scope="module")
def parser():
    return DoclingParser()


@pytest.fixture(scope="module")
def document(parser, sample):
    return normalize(parser(sample).document)


def test_headings(document):
    found = [(b.level, text_of(b)) for b in document.blocks if isinstance(b, Heading)]
    assert found == [
        (1, "1 Scope"), (1, "2 Requirements"), (2, "2.1 Loads"),
        (1, "Annex A Examples"), (2, "A.1 General"),
    ]  # fmt: skip


def test_no_margin_text_in_the_body_and_printed_pages_known(document):
    assert not any("TEST STANDARD" in text_of(b) for b in document.blocks)
    assert [p.printed for p in document.pages] == ["11", "12", "13", "14"]


def test_list_items(document):
    found = [(b.marker, text_of(b)) for b in document.blocks if isinstance(b, ListItem)]
    assert found == [
        ("•", "wind from any direction"),
        ("•", "snow on the roof"),
        ("•", "own weight"),
    ]


def test_tables(document):
    joined, spans = [b for b in document.blocks if isinstance(b, Table)]
    assert [plain(c.runs) for c in joined.cells if c.col == 0] == [
        "Load", "Wind", "Snow", "Ice", "Dead", "Live",
    ]  # fmt: skip
    header = {plain(c.runs): (c.row, c.col, c.rowspan, c.colspan) for c in spans.cells if c.header}
    assert header == {
        "Material": (0, 0, 2, 1), "Strength": (0, 1, 1, 2),
        "Min": (1, 1, 1, 1), "Max": (1, 2, 1, 1),
    }  # fmt: skip


def test_scanned_page_is_read_and_reported(parser, pdfs, tmp_path):
    result = CliRunner().invoke(
        app, ["convert", str(pdfs / "scanned.pdf"), "--to", "html", "--out", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    assert "scanned" in (tmp_path / "scanned.html").read_text("utf-8").lower()
    report = json.loads((tmp_path / "scanned.report.json").read_text("utf-8"))
    assert any("page(s) 2" in w for w in report["warnings"])
