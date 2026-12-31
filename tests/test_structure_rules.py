"""Lessons 3, 4 and 6: formulas, tables and figures."""

import pytest
from builders import doc, fig, grid, para, runs, src, table

from pdf2doc.model import Cell, Figure, Paragraph, Run, Script, Table, Word, plain, text_of
from pdf2doc.normalize import normalize


def only(d):
    assert len(d.blocks) == 1, d.blocks
    return d.blocks[0]


# --- Lesson 3: formulas


def test_scripts_are_kept():
    p = Paragraph(
        (Run("H"), Run("2", Script.SUB), Run("O at 10 m"), Run("2", Script.SUPER)), (src(),)
    )
    assert only(normalize(doc(p))).runs == p.runs


def test_garbled_inline_formula_becomes_a_crop_of_just_that_part():
    words = tuple(
        Word(t, src(left=70 + 40 * i, right=100 + 40 * i))
        for i, t in enumerate(["where", "\ue0a1", "\ue0a2=1", "holds."])
    )
    p = Paragraph(runs("where GLYPH<3> GLYPH<4>=1 holds."), (src(),), words=words)
    out = only(normalize(doc(p))).runs
    assert [bool(r.crop) for r in out] == [False, True, False]
    assert (out[0].text, out[2].text) == ("where ", " holds.")
    assert (out[1].crop.left, out[1].crop.right) == (110, 180)


def test_formula_in_a_bullet_and_over_two_lines_keeps_all_its_crops():
    boxes = [src(left=70, right=80), src(left=400, right=500), src(top=114, left=70, right=90)]
    words = tuple(Word(t, s) for t, s in zip(["•", "\ue0a1", "\ue0a2"], boxes, strict=True))
    p = Paragraph(runs("• \ue0a1 \ue0a2"), (src(),), words=words)
    # The parser may still see the characters, so equal tokens must be cropped as well.
    assert [r.crop for r in only(normalize(doc(p))).runs] == boxes[1:]


def test_garbled_paragraph_without_word_positions_is_cropped_whole():
    d = normalize(doc(para("\ue0a1\ue0a2")))
    assert only(d).runs[0].crop == src()
    assert any("page 1" in w for w in d.warnings)


@pytest.mark.parametrize(
    ("content", "cropped"),
    [
        (runs("∑ Q"), True),
        (runs("\ue0a1"), True),
        ((Run("N"), Run("Ed", Script.SUB), Run(" = 5 A")), True),
        ((Run("CO"), Run("2", Script.SUB)), False),
        (runs("± 5 %"), False),
        (runs("a = 5"), False),
    ],
)
def test_formula_cells_become_images(content, cropped):
    t = Table((Cell(0, 0, content, source=src()),), 1, 1, (src(),))
    assert bool(only(normalize(doc(t))).cells[0].runs[0].crop) is cropped


# --- Lesson 4: tables


def test_spans_are_kept():
    cells = (Cell(0, 0, runs("A"), colspan=2), Cell(1, 0, runs("b")), Cell(1, 1, runs("c")))
    assert only(normalize(doc(Table(cells, 2, 2, (src(),))))).cells == cells


def test_bullet_column_is_folded_into_its_text():
    t = table([["Item", "", "Use"], ["1", "•", "steel"], ["2", "\uf0b7", "wood"]])
    out = only(normalize(doc(t)))
    assert grid(out) == [["Item", "Use"], ["1", "• steel"], ["2", "• wood"]]


def test_bullet_column_folding_shrinks_spans():
    cells = (
        Cell(0, 0, runs("Wide"), colspan=3),
        Cell(1, 0, runs("1")), Cell(1, 1, runs("•")), Cell(1, 2, runs("x")),
    )  # fmt: skip
    out = only(normalize(doc(Table(cells, 2, 3, (src(),)))))
    assert (out.cols, out.cells[0].colspan) == (2, 2)


def test_bullets_inside_a_cell_get_their_own_line():
    out = only(normalize(doc(table([["• a • b"]]))))
    assert grid(out) == [["• a\n• b"]]


def test_table_split_across_pages_is_joined_without_repeating_the_header():
    a = table([["Name", "Value"], ["a", "1"]], page=1, top=700, caption="Table 1 — Loads")
    b = table([["Name", "Value"], ["b", "2"]], page=2, top=60, caption="Table 1 (continued)")
    d = normalize(doc(a, b))
    out = only(d)
    assert grid(out) == [["Name", "Value"], ["a", "1"], ["b", "2"]]
    assert [s.page for s in out.sources] == [1, 2]
    assert plain(out.caption) == "Table 1 — Loads"
    assert any("pages 1-2" in w for w in d.warnings)


def test_continuation_without_header_keeps_its_first_row():
    a, b = table([["N", "V"], ["a", "1"]], top=700), table([["b", "2"], ["c", "3"]], page=2, top=60)
    out = only(normalize(doc(a, b)))
    assert grid(out)[2] == ["b", "2"]
    assert not any(c.header for c in out.cells if c.row >= 1)


@pytest.mark.parametrize(
    "second",
    [
        table([["N", "V"], ["b", "2"]], page=2, caption="Table 2 — Other"),
        table([["N", "V"], ["b", "2"]], page=2, widths=140),
        table([["N", "V", "W"], ["b", "2", "3"]], page=2),
        table([["N", "V"], ["b", "2"]], page=1, top=300),
        table([["N", "V"], ["b", "2"]], page=3),
    ],
)
def test_separate_tables_stay_separate(second):
    assert len(normalize(doc(table([["N", "V"], ["a", "1"]]), second)).blocks) == 2


def test_loose_table_caption_is_attached():
    d = normalize(doc(para("Table 4 — Limits", top=80), table([["a"]], top=100)))
    assert plain(only(d).caption) == "Table 4 — Limits"


# --- Lesson 6: figures


def test_caption_below_and_above():
    below = normalize(doc(fig(top=100), para("Figure 1 — Beam", top=205)))
    above = normalize(doc(para("Fig. 2: Beam", top=80), fig(top=100)))
    assert (text_of(only(below)), only(below).caption_above) == ("Figure 1 — Beam", False)
    assert (text_of(only(above)), only(above).caption_above) == ("Fig. 2: Beam", True)


def test_nearest_caption_wins_when_figures_follow_each_other():
    d = normalize(
        doc(
            para("Figure 1 — A", top=80), fig(top=95),
            para("Figure 2 — B", top=280), fig(top=295),
        )
    )  # fmt: skip
    assert [text_of(b) for b in d.blocks] == ["Figure 1 — A", "Figure 2 — B"]


def test_multi_part_figure_is_one_figure():
    d = normalize(
        doc(
            fig(top=100, left=70, right=250), para("(a) Front", top=202),
            fig(top=100, left=300, right=480), para("(b) Side", top=202),
            para("Figure 3 — Views", top=220),
        )
    )  # fmt: skip
    out = only(d)
    assert isinstance(out, Figure)
    assert [plain(p.label) for p in out.parts] == ["(a) Front", "(b) Side"]
    assert text_of(out) == "Figure 3 — Views"


def test_sentence_about_a_figure_is_not_its_caption():
    d = normalize(doc(fig(), para("Figure 1 shows the beam.", top=205)))
    assert len(d.blocks) == 2


def test_distant_uncaptioned_figure_is_not_a_part():
    d = normalize(doc(fig(top=100), fig(top=600), para("Figure 1 — A", top=705)))
    assert len(d.blocks) == 2


def docling_header(material_top):
    """Table 2 of the sample as Docling reports it: no cell above or below "Material"."""

    def cell(row, col, text, top, **kw):
        left = 77 + 150 * col
        return Cell(row, col, runs(text), source=src(3, top, left, left + 40, 10), **kw)

    material_row = 0 if material_top < 245 else 1
    return Table(
        (
            cell(material_row, 0, "Material", material_top, header=True),
            cell(0, 1, "Strength", 232, colspan=2, header=True),
            cell(1, 1, "Min", 252, header=True), cell(1, 2, "Max", 252, header=True),
            cell(2, 0, "Steel", 272), cell(2, 1, "235", 272), cell(2, 2, "460", 272),
        ),
        3, 3, (src(3, 225, 72, 422, 60),),
    )  # fmt: skip


@pytest.mark.parametrize("top", [240, 246])
def test_label_centred_over_two_rows_gets_its_span_back(top):
    out = only(normalize(doc(docling_header(top))))
    material = next(c for c in out.cells if plain(c.runs) == "Material")
    assert (material.row, material.rowspan) == (0, 2)


def test_cell_in_line_with_its_row_keeps_it_and_the_gap_is_filled():
    out = only(normalize(doc(docling_header(252))))
    material = next(c for c in out.cells if plain(c.runs) == "Material")
    assert (material.row, material.rowspan) == (1, 1)
    # Without a cell in the gap, HTML would shift the rest of the row to the left.
    assert Cell(0, 0, (), header=True) in out.cells


def test_table_without_gaps_is_left_alone():
    t = table([["a", "b"], ["c", ""]])
    assert only(normalize(doc(t))) == t
