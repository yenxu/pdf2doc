"""Lessons 1, 2, 5, 7 and 8: rules on text blocks."""

import pytest
from builders import doc, furniture, head, item, para, src, table

from pdf2doc.model import Heading, ListItem, Paragraph, Role, Run, Script, text_of
from pdf2doc.normalize import normalize
from pdf2doc.numbering import heading_number, looks_like_address


def texts(d):
    return [text_of(b) for b in d.blocks]


# --- Lesson 1: table of contents


TOC = [
    head("Contents", top=50),
    head("1 Scope ........................ 3", top=100),
    head("2 Terms and definitions . . . . . . 4", top=120),
    para("Annex A (informative) Examples …………… xii", top=140),
]


def test_toc_lines_are_dropped_and_real_headings_survive():
    d = normalize(doc(*TOC, head("1 Scope", page=3), para("Body.", page=3, top=130)))
    assert texts(d) == ["1 Scope", "Body."]
    assert isinstance(d.blocks[0], Heading)


def test_keep_toc_keeps_lines_but_not_as_headings():
    d = normalize(doc(*TOC, head("1 Scope", page=3)), keep_toc=True)
    assert [b.role for b in d.blocks if isinstance(b, Paragraph)] == [Role.TOC] * 3
    assert [text_of(b) for b in d.blocks if isinstance(b, Heading)] == ["Contents", "1 Scope"]


def test_wrapped_toc_line_between_entries_is_dropped():
    d = normalize(
        doc(
            para("1 Scope ........ 3", top=100),
            head("2 A long title that wraps to", top=120),
            para("the next line ........ 4", top=134),
        )
    )
    assert texts(d) == []


def test_toc_tables_are_dropped():
    tagged = table([["1 Scope", "3"]], is_toc=True)
    untagged = table([["1 Scope ......", "3"], ["2 Terms ......", "4"]], top=300)
    assert normalize(doc(tagged, untagged)).blocks == ()


@pytest.mark.parametrize("text", ["Wait... 5", "See section 4.2.1", "and so on ...", "Rev 1.2.3 4"])
def test_ordinary_dots_are_not_toc(text):
    assert texts(normalize(doc(para(text)))) == [text]


# --- Lesson 2: heading numbers


@pytest.mark.parametrize(
    ("text", "number", "level"),
    [
        ("4 Requirements", "4", 1),
        ("4. Requirements", "4", 1),
        ("4.2 General", "4.2", 2),
        ("4.2.1 Loads", "4.2.1", 3),
        ("Annex A (normative)", "Annex A", 1),
        ("ANNEX II", "Annex II", 1),
        ("A.1 General", "A.1", 2),
        ("A.1.2 Details", "A.1.2", 3),
        ("►M3 4.2 General ◄", "4.2", 2),
        ("►M3 Annex B ◄", "Annex B", 1),
    ],
)
def test_level_comes_from_number(text, number, level):
    d = normalize(doc(head(text)))
    assert d.blocks == (Heading(head(text).runs, (src(),), level, number),)


@pytest.mark.parametrize("text", ["1000 Brussels", "2026 budget", "3 kg", "A. Smith", "100 % load"])
def test_not_a_heading_number(text):
    assert heading_number(text) is None


@pytest.mark.parametrize(
    "text",
    ["1000 Brussels", "B-1049 Bruxelles", "Rue de la Loi 200", "12 Main Street", "0484 Oslo"],
)
def test_address_lines_become_paragraphs(text):
    assert looks_like_address(text)
    assert isinstance(normalize(doc(head(text))).blocks[0], Paragraph)


@pytest.mark.parametrize("text", ["2026 Budget", "4 Road vehicles", "5.1 Street lighting"])
def test_headings_that_only_resemble_addresses_survive(text):
    assert isinstance(normalize(doc(head(text))).blocks[0], Heading)


def test_headings_are_never_stored_twice():
    d = normalize(doc(head("4 Loads", top=100), head("4 Loads", top=101), para("4 Loads", top=100)))
    assert texts(d) == ["4 Loads"]


def test_same_title_in_different_chapters_is_kept():
    blocks = [head("4 A"), head("General", top=130), head("5 B", page=2), head("General", 2, 130)]
    assert len(normalize(doc(*blocks)).blocks) == 4


def test_number_split_from_its_title_is_joined():
    d = normalize(doc(head("4.2", top=100), head("Loads", top=100.5), para("Body.", top=130)))
    assert texts(d) == ["4.2 Loads", "Body."]
    assert d.blocks[0].level == 2


def test_missed_numbered_heading_is_promoted_but_clauses_are_not():
    d = normalize(doc(para("4.2 Wind loads"), para("4.3 The wall shall resist wind.", top=130)))
    assert [type(b) for b in d.blocks] == [Heading, Paragraph]


def test_unnumbered_heading_nests_below_the_current_chapter():
    d = normalize(
        doc(head("Foreword"), head("4 A", 2), head("4.2 B", 2, 130), head("Note on use", 2, 160))
    )
    assert [b.level for b in d.blocks] == [1, 1, 2, 3]


# --- Lesson 5: lists


def test_bullets_in_one_paragraph_become_separate_items():
    d = normalize(doc(para("The parts are: • steel • wood • glass")))
    assert texts(d) == ["The parts are:", "steel", "wood", "glass"]
    assert [type(b) for b in d.blocks] == [Paragraph] + [ListItem] * 3


def test_list_item_holding_several_bullets_is_split():
    d = normalize(doc(item("steel \uf0b7 wood", depth=1)))
    assert [(text_of(b), b.marker, b.depth) for b in d.blocks] == [
        ("steel", "•", 1),
        ("wood", "•", 1),
    ]


def test_split_keeps_scripts():
    p = Paragraph((Run("• CO"), Run("2", Script.SUB), Run(" • air")), (src(),))
    d = normalize(doc(p))
    assert d.blocks[0].runs == (Run("CO"), Run("2", Script.SUB))


# --- Lesson 7: change markers


@pytest.mark.parametrize(
    "text",
    ["The limit is ►M3 5 mg/l ◄ per day.", "As changed by M1, M2 and M6 of the act.", "►M3", "M3"],
)
def test_change_markers_survive(text):
    assert texts(normalize(doc(para(text)))) == [text]


def test_change_marker_taken_for_a_bullet_is_put_back():
    d = normalize(doc(item("5 mg/l ◄", marker="►M3")))
    assert texts(d) == ["►M3 5 mg/l ◄"]
    assert isinstance(d.blocks[0], Paragraph)


def test_lone_marker_is_not_a_heading():
    assert isinstance(normalize(doc(head("►M3"))).blocks[0], Paragraph)


# --- Lesson 8: headers, footers and page numbers


def test_furniture_gives_printed_page_and_leaves_the_body():
    pages = [(p, furniture(f"EN 1991 — {p + 10}", p)) for p in (1, 2, 3)]
    d = normalize(doc(*[b for p, f in pages for b in (para(f"Text {'abc'[p - 1]}", p), f)]))
    assert texts(d) == ["Text a", "Text b", "Text c"]
    assert [p.printed for p in d.pages] == ["11", "12", "13"]


def test_untagged_running_header_is_found_by_repetition():
    blocks = [b for p in (1, 2, 3) for b in (head("ISO 9001:2015", p, 30), para("Text.", p, 400))]
    assert texts(normalize(doc(*blocks))) == ["Text."] * 3


def test_bare_page_number_in_the_margin_is_removed():
    d = normalize(doc(para("Text."), para("iv", top=810)))
    assert texts(d) == ["Text."]
    assert d.pages[0].printed == "iv"


def test_number_in_the_body_is_not_a_page_number():
    assert texts(normalize(doc(para("42", top=400)))) == ["42"]


def test_table_continued_at_page_top_is_not_furniture():
    d = normalize(doc(para("Once at the top", top=30), para("Other", 2, 30)))
    assert len(d.blocks) == 2


def test_middle_dot_is_a_bullet_as_marker_but_not_inside_text():
    # Docling reports "•" as "·", which is also the multiplication sign in units.
    d = normalize(doc(item("steel", marker="·"), para("· wood"), para("A moment of 5 N · m")))
    assert [(text_of(b), getattr(b, "marker", None)) for b in d.blocks] == [
        ("steel", "•"), ("wood", "•"), ("A moment of 5 N · m", None),
    ]  # fmt: skip
