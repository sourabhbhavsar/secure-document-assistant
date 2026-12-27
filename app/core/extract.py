"""Get text out of an uploaded file. The file is untrusted, so limit what it can cost."""

import io
from pathlib import PurePosixPath

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.core.chunking import Piece, chunk_markdown, chunk_pages

MAX_PAGES = 500
MAX_TEXT = 2_000_000  # characters; a small compressed PDF can expand enormously


class Unreadable(Exception):
    """This file will never work, so there is no point trying again. Safe to show the user."""


def _pdf_pages(data: bytes) -> list[str]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise Unreadable("The PDF is password protected")
        if len(reader.pages) > MAX_PAGES:
            raise Unreadable(f"The PDF has more than {MAX_PAGES} pages")
        pages, total = [], 0
        for page in reader.pages:
            text = page.extract_text().replace("\x00", "")  # Postgres refuses NUL
            total += len(text)
            if total > MAX_TEXT:
                raise Unreadable("The PDF contains too much text")
            pages.append(text)
        return pages
    except Unreadable:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, RecursionError):
        raise Unreadable("The PDF is damaged and could not be read") from None


def extract(filename: str, data: bytes) -> list[Piece]:
    if PurePosixPath(filename).suffix.lower() == ".pdf":
        pieces = chunk_pages(_pdf_pages(data))
    else:
        pieces = chunk_markdown(data.decode("utf-8-sig"))
    if not pieces:
        raise Unreadable("No text found. Scanned pages are not supported yet")
    return pieces
