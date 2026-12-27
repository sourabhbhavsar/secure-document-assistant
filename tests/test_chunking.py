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
    pieces = chunk_markdown("# H\n\n" + "\n\n".join(words), limit=200)
    assert all(len(p.text) <= 200 and p.text.startswith("# H") for p in pieces)
    assert [w for p in pieces for w in p.text.split()[2:]] == words


def test_pdf_chunks_remember_their_page():
    assert [(p.page, p.text) for p in chunk_pages(["a", "", "c"])] == [(1, "a"), (3, "c")]


@pytest.mark.parametrize(
    "name, expected",
    [("hr-compensation-policy-2026.pdf", "CANARY-HR-PDF-4C9B"), ("llm-quick-guide.pdf", "Token")],
)
def test_sample_pdfs_can_be_read(name, expected):
    pieces = extract(name, (SAMPLES / name).read_bytes())
    assert expected in " ".join(p.text for p in pieces)


@pytest.mark.parametrize("name, data", [("x.pdf", b"%PDF-1.7\nbroken"), ("x.md", b"# Only\n")])
def test_files_with_nothing_to_read_are_refused(name, data):
    with pytest.raises(Unreadable):
        extract(name, data)
