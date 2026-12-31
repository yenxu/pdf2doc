"""Draws the fixture PDFs. Kept as code, so what a test relies on is readable here."""

from pathlib import Path

from PIL import Image, ImageDraw
from reportlab.lib.colors import black, lightgrey
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

W, H = A4
FOOTERS = (11, 12, 13, 14)


class Pen:
    """Canvas with y measured from the top, as in the intermediate model."""

    def __init__(self, path: Path) -> None:
        self.c = Canvas(str(path), pagesize=A4, invariant=1)

    def text(self, x, y, text, size=10, bold=False):
        self.c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        self.c.drawString(x, H - y, text)
        return x + self.c.stringWidth(text)

    def scripted(self, x, y, *parts, size=10):
        """Parts are (text, rise): negative is a subscript, positive a superscript."""
        for text, rise in parts:
            x = self.text(x, y - rise, text, size if rise == 0 else size * 0.65)

    def table(self, x, y, widths, rows, height=20):
        for r, row in enumerate(rows):
            cx = x
            for width, cell in zip(widths, row, strict=True):
                if cell is not None:
                    self.c.rect(cx, H - y - height * (r + 1), width, height)
                    self.text(cx + 5, y + height * r + 14, cell, bold=r == 0)
                cx += width

    def page(self, printed):
        self.text(72, 40, "TEST STANDARD 1234:2026", 8)
        self.text(W / 2, H - 30, str(printed), 8)
        self.c.showPage()


BODY = "This paragraph is ordinary body text that a reader expects to find in the output, "


def make_sample(path: Path) -> None:
    p = Pen(path)
    # Page 1: table of contents
    p.text(72, 90, "Contents", 16, bold=True)
    for i, (title, page) in enumerate(
        [("1 Scope", 12), ("2 Requirements", 12), ("2.1 Loads", 12), ("Annex A Examples", 14)]
    ):
        p.text(72, 130 + 18 * i, f"{title} {'.' * (100 - len(title))} {page}")
    p.page(FOOTERS[0])

    # Page 2: headings, scripts, change markers, list, display formula
    p.text(72, 90, "1 Scope", 16, bold=True)
    p.text(72, 115, BODY)
    p.text(72, 128, "and the limit is changed by M1 and M3 for all new buildings.")
    p.scripted(
        72, 155, ("The emission of CO", 0), ("2", -2.5), (" per m", 0), ("2", 4), (" counts.", 0)
    )
    p.text(72, 200, "2 Requirements", 16, bold=True)
    p.text(72, 225, BODY)
    p.text(72, 260, "2.1 Loads", 13, bold=True)
    p.text(72, 285, "The structure shall resist these loads:")
    for i, load in enumerate(["wind from any direction", "snow on the roof", "own weight"]):
        p.text(84, 305 + 16 * i, f"\u2022  {load}")
    p.text(72, 380, "The design value follows from this equation:")
    p.scripted(
        230,
        410,
        ("E", 0),
        ("d", -2.5),
        (" = 1.35 G", 0),
        ("k", -2.5),
        (" + 1.5 Q", 0),
        ("k", -2.5),
        size=12,
    )
    p.text(480, 410, "(1)")
    # The start of a table that goes on after the page break
    p.text(72, 640, "Table 1 \u2014 Load factors", bold=True)
    rows = [
        ("Load", "Symbol", "Factor"),
        ("Wind", "W", "1.5"),
        ("Snow", "S", "1.5"),
        ("Ice", "I", "1.2"),
    ]
    p.table(72, 650, (150, 150, 150), rows)
    p.page(FOOTERS[1])

    # Page 3: the rest of the table, spans, figure
    p.table(72, 70, (150, 150, 150), [rows[0], ("Dead", "G", "1.35"), ("Live", "Q", "1.5")])
    p.text(72, 180, BODY)
    p.text(72, 215, "Table 2 \u2014 Limits", bold=True)
    p.c.rect(72, H - 265, 150, 40)
    p.text(77, 249, "Material", bold=True)
    p.c.rect(222, H - 245, 200, 20)
    p.text(280, 239, "Strength", bold=True)
    for i, (a, b, c) in enumerate(
        [(None, "Min", "Max"), ("Steel", "235", "460"), ("Wood", "14", "50")]
    ):
        y = 245 + 20 * i
        if a:
            p.c.rect(72, H - y - 20, 150, 20)
            p.text(77, y + 14, a)
        for x, value in ((222, b), (322, c)):
            p.c.rect(x, H - y - 20, 100, 20)
            p.text(x + 5, y + 14, value, bold=i == 0)
    p.c.setFillColor(lightgrey)
    p.c.rect(150, H - 520, 280, 130, fill=1)
    p.c.setFillColor(black)
    p.c.line(150, H - 520, 430, H - 390)
    p.c.circle(290, H - 455, 40)
    p.text(200, 540, "Figure 1 \u2014 Simply supported beam", bold=True)
    p.text(72, 580, BODY)
    p.page(FOOTERS[2])

    # Page 4: annex and an address
    p.text(72, 90, "Annex A Examples", 16, bold=True)
    p.text(72, 115, BODY)
    p.text(72, 150, "A.1 General", 13, bold=True)
    p.text(72, 175, BODY)
    p.text(72, 220, "European Commission")
    p.text(72, 233, "1000 Brussels")
    p.page(FOOTERS[3])
    p.c.save()


def make_scanned(path: Path) -> None:
    """Page 1 has text, page 2 only a picture of text, page 3 nothing at all."""
    image = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(image)
    for i in range(6):
        draw.text((150, 200 + 80 * i), "This page was scanned", fill="black", font_size=48)
    p = Pen(path)
    p.text(72, 90, "This page has a text layer.")
    p.c.showPage()
    p.c.drawInlineImage(image, 0, 0, W, H)
    p.c.showPage()
    p.c.showPage()
    p.c.save()
