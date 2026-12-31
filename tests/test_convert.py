"""Whole runs without Docling's models: files, golden HTML, Word structure and exit codes."""

import json
import os
import re
from pathlib import Path

import docx
import pytest
from fakes import fake_parser
from typer.testing import CliRunner

from pdf2doc import cli
from pdf2doc.pdf import read_pages

GOLDEN = Path(__file__).parent / "golden" / "sample.html"


@pytest.fixture
def run(monkeypatch):
    monkeypatch.setattr(cli, "_parser", lambda: fake_parser)
    return lambda *args: CliRunner().invoke(cli.app, ["convert", *map(str, args)])


def test_html_matches_golden_file(run, sample, tmp_path):
    result = run(sample, "--to", "html", "--out", tmp_path)
    assert result.exit_code == 0, result.output
    html = (tmp_path / "sample.html").read_text("utf-8")
    if os.environ.get("UPDATE_GOLDEN"):
        GOLDEN.parent.mkdir(exist_ok=True)
        GOLDEN.write_text(html, "utf-8")
    assert html == GOLDEN.read_text("utf-8")


def test_every_html_image_exists(run, sample, tmp_path):
    run(sample, "--to", "html", "--out", tmp_path)
    links = re.findall(r'src="([^"]+)"', (tmp_path / "sample.html").read_text("utf-8"))
    assert len(links) == 3  # formula, formula cell, figure
    assert all((tmp_path / link).read_bytes().startswith(b"\x89PNG") for link in links)


def test_word_file_has_real_structure(run, sample, tmp_path):
    result = run(sample, "--to", "docx", "--out", tmp_path)
    assert result.exit_code == 0, result.output
    d = docx.Document(str(tmp_path / "sample.docx"))
    styles = [(p.style.name, p.text) for p in d.paragraphs]
    assert ("Heading 1", "1 Scope") in styles
    assert ("Heading 2", "2.1 Loads") in styles
    assert ("Heading 2", "A.1 General") in styles
    assert ("Normal", "1000 Brussels") in styles
    assert ("List Bullet", "wind") in styles
    assert ("List Bullet 2", "gust") in styles
    assert ("Normal", "(a)\tfirst case") in styles
    assert ("Caption", "Figure 1 — Simply supported beam") in styles
    co2 = next(p for p in d.paragraphs if p.text.startswith("CO2"))
    assert [(r.font.subscript, r.font.superscript) for r in co2.runs] == [
        (None, None), (True, False), (None, None), (False, True),
    ]  # fmt: skip
    joined, spans = d.tables
    assert [c.text for c in joined.rows[2].cells] == ["Dead", "G", "1.35"]
    assert spans.cell(0, 0)._tc is spans.cell(1, 0)._tc
    assert spans.cell(0, 1)._tc is spans.cell(0, 2)._tc
    assert len(d.inline_shapes) == 3


def test_report_traces_every_element(run, sample, tmp_path):
    run(sample, "--to", "html", "--out", tmp_path)
    report = json.loads((tmp_path / "sample.report.json").read_text("utf-8"))
    assert report["counts"]["table"] == 2
    assert report["elapsed_seconds"] >= 0
    assert any("split across pages 2-3" in w for w in report["warnings"])
    assert [p["printed_page"] for p in report["pages"]] == ["11", "12", "13", "14"]
    html = (tmp_path / "sample.html").read_text("utf-8")
    assert re.findall(r' id="(e\d+)"', html) == [e["id"] for e in report["elements"]]
    assert all(s["page"] and len(s["bbox"]) == 4 for e in report["elements"] for s in e["sources"])


def test_debug_writes_the_raw_parser_output(run, sample, tmp_path):
    run(sample, "--to", "html", "--out", tmp_path, "--debug")
    assert json.loads((tmp_path / "sample.docling.json").read_text()) == {"schema_name": "raw"}


def test_folder_run_continues_after_a_bad_file_but_reports_it(run, sample, tmp_path):
    for name in ("a.pdf", "bad.pdf", "c.PDF"):
        (tmp_path / name).write_bytes(sample.read_bytes())
    result = run(tmp_path, "--to", "html")
    assert result.exit_code == 1
    assert "bad.pdf" in result.stderr and "1 of 3 files failed" in result.stderr
    assert (tmp_path / "a.html").exists() and (tmp_path / "c.html").exists()


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["missing.pdf", "--to", "html"], "does not exist"),
        ([__file__, "--to", "html"], "not a PDF"),
        (["{empty}", "--to", "html"], "No PDF files"),
        (["{sample}", "--to", "html", "--formulas", "latex"], "not supported yet"),
        (["{broken}", "--to", "html"], "not a valid PDF"),
    ],
)
def test_failures_exit_non_zero_with_a_clear_message(run, sample, tmp_path, args, message):
    (tmp_path / "empty").mkdir()
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"not a pdf")
    names = {"sample": sample, "empty": tmp_path / "empty", "broken": broken}
    result = run(*[a.format(**names) for a in args])
    assert result.exit_code != 0
    assert message in result.stderr
    assert "Traceback" not in result.output


def test_only_pages_without_text_count_as_scanned(pdfs):
    assert [p.scanned for p in read_pages(pdfs / "scanned.pdf")] == [False, True, False]
