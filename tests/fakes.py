"""The sample PDF as a perfect-enough parser would report it, without Docling's models."""

from builders import fig, furniture, head, item, para, runs, src, table

from pdf2doc.model import Cell, Document, Formula, Paragraph, Run, Script, Source, Table
from pdf2doc.parse import Parsed
from pdf2doc.pdf import read_pages


def sample_blocks():
    spans = Table(
        (
            Cell(0, 0, runs("Material"), rowspan=2, header=True),
            Cell(0, 1, runs("Strength"), colspan=2, header=True),
            Cell(1, 1, runs("Min"), header=True), Cell(1, 2, runs("Max"), header=True),
            Cell(2, 0, runs("Steel")), Cell(2, 1, runs("235")),
            Cell(2, 2, runs("∑ 460"), source=Source(3, 327, 268, 345, 282)),
        ),
        3, 3, (Source(3, 72, 225, 422, 285),), runs("Table 2 — Limits"),
    )  # fmt: skip
    first = [["Load", "Symbol", "Factor"], ["Wind", "W", "1.5"]]
    rest = [["Load", "Symbol", "Factor"], ["Dead", "G", "1.35"]]
    return (
        head("Contents", 1, 80),
        head("1 Scope ........................ 12", 1, 120),
        *(furniture(str(n + 10), n) for n in (1, 2, 3, 4)),
        head("1 Scope", 2, 78),
        para("The limit is ►M3 5 mg/l ◄ for A & B <new>.", 2, 105),
        Paragraph(
            (Run("CO"), Run("2", Script.SUB), Run(" per m"), Run("2", Script.SUPER)),
            (src(2, 145),),
        ),
        head("2 Requirements", 2, 188),
        head("2.1 Loads", 2, 250),
        item("wind", 2, 296), item("gust", 2, 304, depth=1), item("snow", 2, 312),
        item("first case", 2, 330, marker="(a)"),
        Formula("E_d = 1.35 G_k", (Source(2, 228, 398, 500, 415),)),
        table(first, 2, 650, caption="Table 1 — Load factors", widths=150),
        table(rest, 3, 70, widths=150),
        spans,
        fig(3, 390, 150, 430, 130),
        para("Figure 1 — Simply supported beam", 3, 530),
        head("Annex A Examples", 4, 78),
        head("A.1 General", 4, 140),
        head("1000 Brussels", 4, 223),
    )  # fmt: skip


def fake_parser(path):
    if path.stem.startswith("bad"):
        raise RuntimeError("model crashed")
    pages = read_pages(path)
    return Parsed(Document("Sample", pages, sample_blocks()), lambda: {"schema_name": "raw"})
