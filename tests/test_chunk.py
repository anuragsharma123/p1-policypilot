from collections import Counter

import pytest

from policypilot.ingest.body import read_body
from policypilot.ingest.chunk import chunk_blocks, set_level_header
from policypilot.ingest.pipeline import run_baseline
from policypilot.model import Block

KEY = ("DOC-1", 1)


def _h(text: str, level: int = 2) -> Block:
    return Block(kind="heading", text=text, level=level)


def _p(words: int, tag: str = "w") -> Block:
    return Block(kind="para", text=" ".join([tag] * words))


def _words(text: str) -> int:
    return len(text.split())


# --- small, hand-made inputs ---


def test_empty_input_gives_no_chunks():
    assert chunk_blocks([], KEY) == []


def test_only_headings_gives_no_chunks():
    assert chunk_blocks([_h("Title", 1), _h("Section")], KEY) == []


def test_heading_starts_new_chunk_with_its_own_label():
    blocks = [_h("Title", 1), _h("A"), _p(5, "a"), _h("B"), _p(3, "b")]
    chunks = chunk_blocks(blocks, KEY)
    assert [(c.heading, c.text) for c in chunks] == [
        ("Title > A", "a a a a a"),
        ("Title > B", "b b b"),
    ]


def test_heading_path_goes_deeper():
    blocks = [_h("T", 1), _h("S", 2), _h("Step", 3), _p(2)]
    assert chunk_blocks(blocks, KEY)[0].heading == "T > S > Step"


def test_heading_path_same_level_replaces():
    blocks = [_h("T", 1), _h("Step 1", 3), _p(2), _h("Step 2", 3), _p(2)]
    assert [c.heading for c in chunk_blocks(blocks, KEY)] == [
        "T > Step 1",
        "T > Step 2",
    ]


def test_heading_path_going_up_drops_deeper_levels():
    # "Records" (2) ends the "Procedure" section and its step (3)
    blocks = [
        _h("T", 1),
        _h("Procedure"),
        _h("Step 6", 3),
        _p(2, "s"),
        _h("Records"),
        _p(2, "r"),
    ]
    assert [c.heading for c in chunk_blocks(blocks, KEY)] == [
        "T > Procedure > Step 6",
        "T > Records",
    ]


def test_heading_path_going_up_with_no_text_between():
    # headings arriving back to back (no open chunk) also drop deeper levels
    blocks = [_h("T", 1), _h("A"), _h("A.1", 3), _h("B"), _p(2)]
    assert chunk_blocks(blocks, KEY)[0].heading == "T > B"


def test_text_before_first_heading_then_heading():
    blocks = [_p(2, "x"), _h("A"), _p(2, "y")]
    assert [c.heading for c in chunk_blocks(blocks, KEY)] == ["", "A"]


def test_set_level_header_does_not_change_input():
    level = {1: "T", 2: "A", 3: "A.1"}
    assert set_level_header(level, _h("B")) == {1: "T", 2: "B"}
    assert level == {1: "T", 2: "A", 3: "A.1"}


def test_text_before_any_heading_has_empty_heading():
    chunks = chunk_blocks([_p(4)], KEY)
    assert len(chunks) == 1
    assert chunks[0].heading == ""


def test_blocks_joined_with_newline():
    chunks = chunk_blocks([_h("A"), _p(2, "x"), _p(2, "y")], KEY)
    assert chunks[0].text == "x x\ny y"


def test_seq_and_version_key():
    blocks = [_h("A"), _p(2), _h("B"), _p(2), _h("C"), _p(2)]
    chunks = chunk_blocks(blocks, KEY)
    assert [c.seq for c in chunks] == [0, 1, 2]
    assert all(c.version_key == KEY for c in chunks)


def test_size_limit_closes_chunk_and_keeps_the_block():
    # 4 x 100 words, no headings: closes once 300 are collected, the 4th block
    # starts the next chunk (nothing lost, heading stays the same)
    blocks = [_h("A"), _p(100, "a"), _p(100, "b"), _p(100, "c"), _p(100, "d")]
    chunks = chunk_blocks(blocks, KEY)
    assert [_words(c.text) for c in chunks] == [300, 100]
    assert chunks[1].text == " ".join(["d"] * 100)
    assert [c.heading for c in chunks] == ["A", "A"]


def test_last_chunk_is_kept():
    chunks = chunk_blocks([_h("A"), _p(2), _h("Last"), _p(3, "z")], KEY)
    assert chunks[-1].heading == "Last"
    assert chunks[-1].text == "z z z"


# --- real corpus ---


@pytest.fixture(scope="module")
def all_chunks():
    _, versions, _ = run_baseline()
    return [(v, read_body(v.content_file)) for v in versions]


def test_cps_sop_228_headings(all_chunks):
    v, blocks = next(x for x in all_chunks if x[0].doc_id == "CPS-SOP-228")
    chunks = chunk_blocks(blocks, (v.doc_id, v.version))
    title = "CPS-SOP-228 — Escalating Disputes to Complaints"
    assert [c.heading for c in chunks[:4]] == [
        f"{title} > Document Control",
        f"{title} > 1 Purpose",
        f"{title} > 2 Scope and Applicability > 2.1 In Scope",
        f"{title} > 2 Scope and Applicability > 2.2 Out of Scope",
    ]
    assert chunks[0].text.startswith("| Field | Value |\n| Document ID | CPS-SOP-228 |")


def test_wi_011_heading_paths(all_chunks):
    v, blocks = next(x for x in all_chunks if x[0].doc_id == "WI-011")
    chunks = chunk_blocks(blocks, (v.doc_id, v.version))
    title = "WI-011 — Calculating business days"
    assert chunks[1].heading == f"{title} > Purpose"
    assert chunks[3].heading == f"{title} > Procedure > 2. Verify the calendar standard"
    # back up to level 2: the procedure steps are gone
    assert chunks[8].heading == f"{title} > Related pages"


def test_pdf_without_headings_is_cut_by_size(all_chunks):
    v, blocks = next(x for x in all_chunks if x[0].doc_id == "CT-2022-02")
    chunks = chunk_blocks(blocks, (v.doc_id, v.version))
    assert len(chunks) == 10
    assert all(c.heading == "" for c in chunks)


def test_corpus_no_text_lost_or_reordered(all_chunks):
    total = 0
    empty = 0
    for v, blocks in all_chunks:
        chunks = chunk_blocks(blocks, (v.doc_id, v.version))
        texts = [b.text for b in blocks if b.kind != "heading"]
        assert [t for c in chunks for t in c.text.split("\n")] == texts
        assert [c.seq for c in chunks] == list(range(len(chunks)))
        total += len(chunks)
        empty += not chunks
    assert total == 8019
    # 7 scanned pdf, 7 xlsx, 8 pptx, 6 regulations with only a title ("[Reserved]")
    assert empty == 28


def test_corpus_chunk_sizes(all_chunks):
    sizes = Counter()
    for v, blocks in all_chunks:
        for c in chunk_blocks(blocks, (v.doc_id, v.version)):
            sizes["over 700" if _words(c.text) > 700 else "ok"] += 1
    assert sizes["over 700"] == 0
