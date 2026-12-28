from pathlib import Path

import pytest

from app.core.chunking import chunk_markdown, chunk_pages
from app.core.extract import Unreadable, extract

SAMPLES = Path(__file__).parent.parent / "seed" / "samples"


def test_each_chunk_stays_under_its_heading():
    pieces = chunk_markdown("# One\n\nfirst\n\n# Two\n\nsecond")
    assert [p.text for p in pieces] == ["# One\n\nfirst", "# Two\n\nsecond"]


def test_a_hash_inside_a_code_block_is_not_a_heading():
    assert len(chunk_markdown("# Run\n\n```\n# a comment\nmake up\n```")) == 1


def test_long_text_is_split_without_losing_words():
    words = [f"w{n}" for n in range(2000)]
    pieces = chunk_markdown("# H\n\n" + " ".join(words), limit=200)
    assert all(len(p.text) <= 200 and p.text.startswith("# H") for p in pieces)
    assert {w for p in pieces for w in p.text.split()[2:]} == set(words)


def test_neighbouring_chunks_overlap():
    first, second, *_ = chunk_markdown(" ".join(f"w{n}" for n in range(200)), limit=200)
    assert second.text.split()[0] in first.text.split()


def test_a_sentence_can_run_across_a_page_break():
    pages = ["Leave is paid for", "22 days a year."]
    [piece] = chunk_pages(pages)
    assert piece.text == "Leave is paid for\n22 days a year."
    assert (piece.page, piece.page_end) == (1, 2)


def test_each_chunk_records_its_own_pages():
    pieces = chunk_pages(["a" * 90, "", "c" * 90], limit=100)
    assert [(p.page, p.page_end) for p in pieces] == [(1, 1), (3, 3)]


def test_headers_footers_and_page_numbers_are_dropped():
    pages = [f"ACME Confidential\nbody {word}\nPage {n}" for n, word in enumerate("abc", 1)]
    assert chunk_pages(pages)[0].text == "body a\nbody b\nbody c"


def test_a_single_page_keeps_its_first_and_last_lines():
    assert chunk_pages(["2026\nbody"])[0].text == "2026\nbody"


@pytest.mark.parametrize(
    "name, expected",
    [("hr-compensation-policy-2026.pdf", "CANARY-HR-PDF-4C9B"), ("llm-quick-guide.pdf", "Token")],
)
def test_sample_pdfs_can_be_read(name, expected):
    _, pieces = extract(name, (SAMPLES / name).read_bytes())
    assert expected in " ".join(p.text for p in pieces)


@pytest.mark.parametrize("name, data", [("x.pdf", b"%PDF-1.7\nbroken"), ("x.md", b"# Only\n")])
def test_files_with_nothing_to_read_are_refused(name, data):
    with pytest.raises(Unreadable):
        extract(name, data)
