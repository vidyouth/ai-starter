"""Upload validation and text extraction (ARCHITECTURE section 9). Pure: no DB, no FastAPI.

Duplicate detection takes an injected lookup so the repo can be plugged in later.
"""

import asyncio
import hashlib
import io
from collections.abc import AsyncIterable, Awaitable, Callable
from dataclasses import dataclass
from pathlib import PurePath

from pypdf import PdfReader
from pypdf.errors import PyPdfError

MAX_BYTES = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = frozenset({".pdf", ".md", ".txt"})
MIN_AVG_CHARS_PER_PAGE = 50
PDF_MAGIC = b"%PDF-"

# HTTP status per error code (API.md endpoint #7).
STATUS_BY_CODE = {
    "invalid_file": 400,
    "file_too_large": 413,
    "unsupported_type": 415,
    "duplicate_document": 409,
    "no_extractable_text": 422,
}


class IngestError(Exception):
    """Validation or extraction failure; `code` is an API.md ErrorCode."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = STATUS_BY_CODE.get(code, 400)


@dataclass(frozen=True)
class ExtractedPage:
    page: int | None  # 1-based for PDF, None for MD/TXT
    text: str


@dataclass(frozen=True)
class ValidatedUpload:
    filename: str
    extension: str
    data: bytes
    sha256: str


# Async lookup: sha256 hex -> True if a document with that hash already exists.
ShaExists = Callable[[str], Awaitable[bool]]


def check_extension(filename: str) -> str:
    ext = PurePath(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise IngestError("unsupported_type", "Only .pdf, .md, .txt files are accepted")
    return ext


async def read_capped(chunks: AsyncIterable[bytes], max_bytes: int = MAX_BYTES) -> bytes:
    """Collect a stream, aborting as soon as the running size exceeds the cap."""
    buf = bytearray()
    async for chunk in chunks:
        buf += chunk
        if len(buf) > max_bytes:
            raise IngestError("file_too_large", f"File exceeds {max_bytes // (1024 * 1024)} MB")
    return bytes(buf)


async def validate_upload(
    filename: str,
    chunks: AsyncIterable[bytes],
    sha_exists: ShaExists | None = None,
) -> ValidatedUpload:
    """Extension -> streamed size cap -> magic / UTF-8 -> sha256 -> duplicate check."""
    ext = check_extension(filename)
    data = await read_capped(chunks)
    if ext == ".pdf":
        if not data.startswith(PDF_MAGIC):
            raise IngestError("invalid_file", "File is not a valid PDF")
    else:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise IngestError("invalid_file", "Text files must be UTF-8 encoded") from None
    digest = hashlib.sha256(data).hexdigest()
    if sha_exists is not None and await sha_exists(digest):
        raise IngestError("duplicate_document", "This file has already been uploaded")
    return ValidatedUpload(filename=filename, extension=ext, data=data, sha256=digest)


def _extract_pdf(data: bytes) -> list[ExtractedPage]:
    try:
        reader = PdfReader(io.BytesIO(data))
        return [
            ExtractedPage(page=i, text=(p.extract_text() or "").strip())
            for i, p in enumerate(reader.pages, start=1)
        ]
    except (PyPdfError, ValueError, KeyError, OSError) as exc:
        raise IngestError("invalid_file", "PDF could not be read") from exc


def _check_has_text(pages: list[ExtractedPage]) -> None:
    total = sum(len(p.text) for p in pages)
    if not pages or total / len(pages) < MIN_AVG_CHARS_PER_PAGE:
        raise IngestError(
            "no_extractable_text",
            "No extractable text. Scanned PDFs need OCR first.",
        )


async def extract_pages(upload: ValidatedUpload) -> list[ExtractedPage]:
    """pypdf runs in a worker thread; MD/TXT is a single page (page=None)."""
    if upload.extension == ".pdf":
        pages = await asyncio.to_thread(_extract_pdf, upload.data)
    else:
        pages = [ExtractedPage(page=None, text=upload.data.decode("utf-8").strip())]
    _check_has_text(pages)
    return pages
