"""Table fixes: bullet columns, line breaks in cells, tables split across pages."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import replace
from statistics import median

from pdf2doc.model import Block, Cell, Document, Run, Runs, Table, plain, slice_runs, strip_runs
from pdf2doc.symbols import BULLET, BULLETS, is_bullet

# Points. Column edges of one table drift slightly between pages.
_EDGE_TOLERANCE = 8.0
_CONTINUED = re.compile(r"\b(continued|concluded|cont\.|cont['’]d)", re.I)
_BULLET_AT = re.compile(rf"(?:^|(?<=\s))[{BULLETS}](?=\s)")


def fold_bullet_columns(doc: Document) -> Document:
    def fix(b: Block) -> Block:
        if not isinstance(b, Table):
            return b
        b = _fold(b)
        return replace(b, cells=tuple(replace(c, runs=_break_lines(c.runs)) for c in b.cells))

    return replace(doc, blocks=tuple(fix(b) for b in doc.blocks))


def _fold(table: Table) -> Table:
    col = next((c for c in range(table.cols - 1) if _only_bullets(table, c)), None)
    if col is None:
        return table
    marks = {c.row: c for c in table.cells if c.col == col and is_bullet(plain(c.runs))}
    cells: list[Cell] = []
    for c in table.cells:
        if c.col == col and c.colspan == 1:
            continue
        if c.col <= col < c.col + c.colspan:
            c = replace(c, colspan=c.colspan - 1)
        elif c.col > col:
            if c.col == col + 1 and c.row in marks:
                c = replace(c, runs=(Run(f"{BULLET} "), *c.runs))
            c = replace(c, col=c.col - 1)
        cells.append(c)
    # A table can hold several bullet columns; each pass removes one.
    return _fold(replace(table, cells=tuple(cells), cols=table.cols - 1))


def _only_bullets(table: Table, col: int) -> bool:
    texts = [plain(c.runs) for c in table.cells if c.col == col and c.colspan == 1]
    filled = [t for t in texts if t.strip()]
    if not filled or not all(is_bullet(t) for t in filled):
        return False
    # A column of dots under its own header is a check mark column, which has a meaning.
    beside = [c for c in table.cells if c.col == col + 1 and plain(c.runs).strip()]
    marked = {c.row for c in table.cells if c.col == col and is_bullet(plain(c.runs))}
    return marked <= {c.row for c in beside}


def _break_lines(runs: Runs) -> Runs:
    text = plain(runs)
    starts = [m.start() for m in _BULLET_AT.finditer(text)]
    if not starts:
        return runs
    out: list[Run] = []
    bounds = sorted({0, *starts, len(text)})
    for start, end in zip(bounds, bounds[1:], strict=False):
        piece = strip_runs(slice_runs(runs, start, end))
        if not piece:
            continue
        if out:
            out.append(Run("\n"))
        if start in starts:
            # Symbol-font bullets have no glyph outside the PDF, so use a standard one.
            out += [Run(BULLET), *slice_runs(piece, 1)]
        else:
            out += piece
    return _merge_plain(out)


def _merge_plain(runs: list[Run]) -> Runs:
    out: list[Run] = []
    for r in runs:
        if out and out[-1].script == r.script and not (out[-1].crop or r.crop):
            out[-1] = replace(out[-1], text=out[-1].text + r.text)
        else:
            out.append(r)
    return tuple(out)


def join_split_tables(doc: Document) -> Document:
    out: list[Block] = []
    warnings = list(doc.warnings)
    for b in doc.blocks:
        prev = out[-1] if out else None
        if isinstance(prev, Table) and isinstance(b, Table) and _continues(prev, b):
            out[-1] = _join(prev, b)
            first, last = prev.sources[0].page, b.sources[-1].page
            warnings.append(f"Joined a table split across pages {first}-{last}; please check it.")
        else:
            out.append(b)
    return replace(doc, blocks=tuple(out), warnings=tuple(warnings))


def _continues(a: Table, b: Table) -> bool:
    if b.sources[0].page != a.sources[-1].page + 1 or a.cols != b.cols:
        return False
    if b.caption and not _CONTINUED.search(plain(b.caption)):
        return plain(b.caption) == plain(a.caption)
    left_a, left_b = _column_edges(a), _column_edges(b)
    shared = left_a.keys() & left_b.keys()
    return bool(shared) and all(abs(left_a[c] - left_b[c]) <= _EDGE_TOLERANCE for c in shared)


def _column_edges(table: Table) -> dict[int, float]:
    # The leftmost text of a column, since centred cells start further in.
    last_page = [c for c in table.cells if c.colspan == 1 and c.source]
    edges: dict[int, list[float]] = defaultdict(list)
    for c in last_page:
        assert c.source
        edges[c.col].append(c.source.left)
    return {col: min(lefts) for col, lefts in edges.items()}


def _join(a: Table, b: Table) -> Table:
    header_a, header_b = _header(a), _header(b)
    repeated = len(header_b) if header_b and header_b == header_a[: len(header_b)] else 0
    shift = a.rows - repeated
    moved = tuple(
        # A continuation has no header of its own: the model just marks any first row as one.
        replace(c, row=c.row + shift, header=False)
        for c in b.cells
        if c.row >= repeated
    )
    return replace(
        a, cells=a.cells + moved, rows=a.rows + b.rows - repeated, sources=a.sources + b.sources
    )


def _header(table: Table) -> list[list[tuple[int, str]]]:
    rows = sorted({c.row for c in table.cells if c.header})
    return [
        [(c.col, " ".join(plain(c.runs).split())) for c in table.cells if c.row == row]
        for row in rows
    ]


def fill_gaps(doc: Document) -> Document:
    """Give every grid position a cell: a missing one shifts the rest of its row in HTML."""
    return replace(doc, blocks=tuple(_fill(b) if isinstance(b, Table) else b for b in doc.blocks))


def _fill(table: Table) -> Table:
    gaps = {(r, c) for r in range(table.rows) for c in range(table.cols)} - _covered(table.cells)
    if not gaps:
        return table
    middles = _row_middles(table)
    cells = []
    for cell in table.cells:
        cell = _regain_span(cell, gaps, middles)
        gaps -= _covered((cell,))
        cells.append(cell)
    header_rows = {c.row for c in table.cells if c.header}
    empty = [Cell(r, c, (), header=r in header_rows) for r, c in sorted(gaps)]
    return replace(table, cells=(*cells, *empty))


def _regain_span(cell: Cell, gaps: set[tuple[int, int]], middles: dict[int, float]) -> Cell:
    """A label centred over two rows is reported in one of them, with a gap in the other.

    Its height on the page shows it: it sits between the two rows, not in line with either.
    """
    if cell.rowspan > 1 or cell.source is None or cell.row not in middles:
        return cell
    middle = (cell.source.top + cell.source.bottom) / 2
    for other in (cell.row - 1, cell.row + 1):
        if other not in middles or any(
            (other, c) not in gaps for c in range(cell.col, cell.col + cell.colspan)
        ):
            continue
        # 0 is in line with its own row, 1 with the other one.
        shift = (middle - middles[cell.row]) / (middles[other] - middles[cell.row] or 1)
        if 0.25 <= shift <= 0.75:
            return replace(cell, row=min(cell.row, other), rowspan=2)
    return cell


def _row_middles(table: Table) -> dict[int, float]:
    # A joined table has rows on two pages, where heights cannot be compared.
    if len({s.page for s in table.sources}) > 1:
        return {}
    found: dict[int, list[float]] = defaultdict(list)
    for c in table.cells:
        if c.rowspan == 1 and c.source:
            found[c.row].append((c.source.top + c.source.bottom) / 2)
    return {row: median(values) for row, values in found.items()}


def _covered(cells: tuple[Cell, ...]) -> set[tuple[int, int]]:
    return {
        (r, k)
        for c in cells
        for r in range(c.row, c.row + c.rowspan)
        for k in range(c.col, c.col + c.colspan)
    }
