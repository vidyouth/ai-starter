import io
from collections.abc import AsyncIterator

import pytest
from reportlab.pdfgen import canvas

from app.services.ingest.extract import (
    IngestError,
    extract_pages,
    validate_upload,
)

LONG = "Replace the spindle bearing every 2000 hours and check coolant pressure."


def make_pdf(pages: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for text in pages:
        if text:
            c.drawString(72, 700, text)
        c.showPage()
    c.save()
    return buf.getvalue()


async def stream(data: bytes, size: int = 64 * 1024) -> AsyncIterator[bytes]:
    for i in range(0, len(data), size):
        yield data[i : i + size]


@pytest.mark.parametrize(
    ("filename", "data", "code"),
    [
        ("tool.exe", b"MZ\x90", "unsupported_type"),
        ("big.txt", b"a" * (11 * 1024 * 1024), "file_too_large"),
        ("fake.pdf", b"not a pdf at all", "invalid_file"),
        ("bad.txt", b"\xff\xfe\xfa", "invalid_file"),
    ],
)
async def test_rejections(filename: str, data: bytes, code: str) -> None:
    with pytest.raises(IngestError) as ei:
        await validate_upload(filename, stream(data))
    assert ei.value.code == code


async def test_size_cap_aborts_while_streaming() -> None:
    consumed = 0

    async def gen() -> AsyncIterator[bytes]:
        nonlocal consumed
        for _ in range(100):
            consumed += 1
            yield b"a" * (1024 * 1024)

    with pytest.raises(IngestError) as ei:
        await validate_upload("x.md", gen())
    assert ei.value.code == "file_too_large"
    assert ei.value.status_code == 413
    assert consumed == 11


async def test_duplicate_sha() -> None:
    seen: set[str] = set()

    async def exists(sha: str) -> bool:
        return sha in seen

    first = await validate_upload("a.md", stream(b"# hi"), exists)
    seen.add(first.sha256)
    with pytest.raises(IngestError) as ei:
        await validate_upload("b.md", stream(b"# hi"), exists)
    assert ei.value.code == "duplicate_document"
    assert ei.value.status_code == 409


async def test_two_page_pdf() -> None:
    up = await validate_upload("m.PDF", stream(make_pdf([LONG, LONG + " Page two."])))
    pages = await extract_pages(up)
    assert [p.page for p in pages] == [1, 2]
    assert "spindle" in pages[0].text


async def test_scanned_pdf_has_no_text() -> None:
    up = await validate_upload("scan.pdf", stream(make_pdf(["", ""])))
    with pytest.raises(IngestError) as ei:
        await extract_pages(up)
    assert ei.value.code == "no_extractable_text"


async def test_corrupt_pdf_with_magic_is_invalid() -> None:
    up = await validate_upload("c.pdf", stream(b"%PDF-1.7 garbage"))
    with pytest.raises(IngestError) as ei:
        await extract_pages(up)
    assert ei.value.code == "invalid_file"


async def test_markdown_single_page() -> None:
    up = await validate_upload("n.md", stream(f"# Title\n\n{LONG}".encode()))
    pages = await extract_pages(up)
    assert len(pages) == 1
    assert pages[0].page is None
