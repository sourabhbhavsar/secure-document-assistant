"""Split a document into pieces small enough to search and quote.

The splitting is LangChain's RecursiveCharacterTextSplitter: it cuts at paragraphs first,
then lines, then words, and neighbouring chunks overlap a little so that a sentence at a
cut is whole in one of them. Around it we add two things. Markdown chunks stay under one
heading. PDF pages are joined first, so text can run on across a page break, and each chunk
records the pages it came from.
"""

import re
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter

MAX_CHARS = 1500
OVERLAP = 200
_HEADING = re.compile(r"#{1,6}\s")
_PAGE_NUMBER = re.compile(r"(page\s*)?\d+(\s*(of|/)\s*\d+)?", re.IGNORECASE)


@dataclass(frozen=True)
class Piece:
    text: str
    page: int | None = None  # first page, PDFs only
    page_end: int | None = None


def _splitter(limit: int, overlap: int) -> RecursiveCharacterTextSplitter:
    return RecursiveCharacterTextSplitter(
        chunk_size=limit, chunk_overlap=min(overlap, limit // 4), add_start_index=True
    )


def _sections(text: str):
    """(heading line, body) pairs. A '#' inside a code fence is not a heading."""
    heading, body, fenced = "", [], False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if not fenced and _HEADING.match(line):
            yield heading, "\n".join(body)
            heading, body = line, []
        else:
            body.append(line)
    yield heading, "\n".join(body)


def chunk_markdown(text: str, limit: int = MAX_CHARS, overlap: int = OVERLAP) -> list[Piece]:
    pieces = []
    for heading, body in _sections(text.replace("\r\n", "\n")):
        # Every chunk repeats its heading, so it still makes sense on its own.
        prefix = f"{heading[:200]}\n\n" if heading else ""
        parts = _splitter(limit - len(prefix), overlap).split_text(body)
        pieces.extend(Piece(prefix + part) for part in parts)
    return pieces


def _without_margins(pages: list[str]) -> list[str]:
    """Drop page numbers and repeated headers and footers, which would land mid-sentence.

    Only the first and last line of a page are considered. A line counts as repeated when it
    is on at least three pages and on more than half of them.
    """
    lines = [page.strip().split("\n") for page in pages]
    edges = Counter(edge for page in lines for edge in {page[0].strip(), page[-1].strip()})
    repeated = {line for line, n in edges.items() if n >= 3 and n > len(pages) / 2}

    def is_margin(line: str) -> bool:
        return line.strip() in repeated or bool(_PAGE_NUMBER.fullmatch(line.strip()))

    for page in lines:
        if len(pages) > 1:
            if page and is_margin(page[0]):
                page.pop(0)
            if page and is_margin(page[-1]):
                page.pop()
    return ["\n".join(page).strip() for page in lines]


def join_pages(pages: list[str]) -> tuple[str, list[int], list[int]]:
    """The pages as one text, with where each begins and its page number."""
    text, starts, numbers = "", [], []
    for number, page in enumerate(_without_margins(pages), start=1):
        if not page:
            continue
        if text:
            text += "\n"
        starts.append(len(text))  # where this page begins in the joined text
        numbers.append(number)
        text += page
    return text, starts, numbers


def chunk_pages(pages: list[str], limit: int = MAX_CHARS, overlap: int = OVERLAP) -> list[Piece]:
    text, starts, numbers = join_pages(pages)

    def page_at(offset: int) -> int:
        return numbers[bisect_right(starts, offset) - 1]

    pieces = []
    for document in _splitter(limit, overlap).create_documents([text]):
        start = document.metadata["start_index"]
        end = start + len(document.page_content) - 1
        pieces.append(Piece(document.page_content, page=page_at(start), page_end=page_at(end)))
    return pieces
