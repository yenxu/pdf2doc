"""Short constructors, so each test shows only what it is about."""

from pdf2doc.model import (
    Block,
    Cell,
    Document,
    Figure,
    Furniture,
    Heading,
    ListItem,
    Page,
    Paragraph,
    Part,
    Run,
    Source,
    Table,
)


def src(page=1, top=100.0, left=70.0, right=500.0, height=12.0):
    return Source(page, left, top, right, top + height)


def runs(text):
    return (Run(text),) if text else ()


def para(text, page=1, top=100.0, **kw):
    return Paragraph(runs(text), (src(page, top),), **kw)


def head(text, page=1, top=100.0, **kw):
    return Heading(runs(text), (src(page, top),), **kw)


def item(text, page=1, top=100.0, **kw):
    return ListItem(runs(text), (src(page, top),), **kw)


def furniture(text, page=1, top=800.0):
    return Furniture(text, (src(page, top),))


def fig(page=1, top=100.0, left=70.0, right=300.0, height=100.0, caption=""):
    return Figure((Part(src(page, top, left, right, height)),), runs(caption))


def table(rows, page=1, top=100.0, header=True, caption="", widths=100.0, is_toc=False):
    cells = tuple(
        Cell(
            r, c, runs(text), header=header and r == 0,
            source=src(page, top + 15 * r, 70 + widths * c, 70 + widths * (c + 1) - 5),
        )
        for r, row in enumerate(rows)
        for c, text in enumerate(row)
    )  # fmt: skip
    return Table(
        cells,
        len(rows),
        len(rows[0]),
        (src(page, top, 70, 70 + widths * len(rows[0]), 15 * len(rows)),),
        runs(caption),
        is_toc,
    )


def doc(*blocks: Block, pages=None):
    count = pages or max((s.page for b in blocks for s in b.sources), default=1)
    return Document("t", tuple(Page(n, 595, 842) for n in range(1, count + 1)), blocks)


def grid(t):
    out = [["" for _ in range(t.cols)] for _ in range(t.rows)]
    for c in t.cells:
        out[c.row][c.col] = "".join(r.text for r in c.runs)
    return out
