"""Split a document into pieces small enough to search and quote.

Structure first: a chunk never crosses a heading (Markdown) or a page (PDF), so a citation
can say where it came from. Within one of those, whole paragraphs are packed together.
"""

import re
from dataclasses import dataclass

MAX_CHARS = 1500
_HEADING = re.compile(r"#{1,6}\s")


@dataclass(frozen=True)
class Piece:
    text: str
    page: int | None = None


def _blocks(text: str, limit: int):
    """Paragraphs, falling back to lines and then to hard cuts when one is too long."""
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip("\n")
        if len(paragraph) <= limit:
            if paragraph.strip():
                yield paragraph
            continue
        for line in paragraph.split("\n"):
            for start in range(0, len(line), limit):
                yield line[start : start + limit]


def _pack(text: str, limit: int) -> list[str]:
    packed: list[str] = []
    for block in _blocks(text, limit):
        if packed and len(packed[-1]) + len(block) + 2 <= limit:
            packed[-1] += "\n\n" + block
        else:
            packed.append(block)
    return packed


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


def chunk_markdown(text: str, limit: int = MAX_CHARS) -> list[Piece]:
    pieces = []
    for heading, body in _sections(text.replace("\r\n", "\n")):
        # Every chunk repeats its heading, so it still makes sense on its own.
        prefix = f"{heading[:200]}\n\n" if heading else ""
        for part in _pack(body, limit - len(prefix)):
            pieces.append(Piece(prefix + part))
    return pieces


def chunk_pages(pages: list[str], limit: int = MAX_CHARS) -> list[Piece]:
    return [
        Piece(part, page=number)
        for number, page in enumerate(pages, start=1)
        for part in _pack(page, limit)
    ]
