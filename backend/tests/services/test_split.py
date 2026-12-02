import random

from app.services.ingest.extract import ExtractedPage
from app.services.ingest.split import (
    MAX_CHARS,
    MIN_CHARS,
    OutlineEntry,
    split_pages,
)

SENT = "Check the coolant pressure and log the reading before restarting the line. "


def prose(n_chars: int) -> str:
    return (SENT * (n_chars // len(SENT) + 1))[:n_chars].strip()


def assert_overlap(a: str, b: str) -> None:
    assert any(a.endswith(b[:n]) for n in range(60, 125)), "no overlap between chunks"


def test_markdown_nested_heading_path() -> None:
    md = (
        f"# Manual\n\nIntro text.\n\n## Safety\n\n{prose(2500)}\n\n"
        f"### Lockout\n\n{prose(900)}\n\n## Operation\n\nShort body.\n\n"
        "```\n# not a heading\n```\n"
    )
    chunks = split_pages([ExtractedPage(None, md)])
    paths = {tuple(c.heading_path) for c in chunks}
    assert ("Manual",) in paths
    assert ("Manual", "Safety") in paths
    assert ("Manual", "Safety", "Lockout") in paths
    assert ("Manual", "Operation") in paths
    assert not any("not a heading" in " ".join(c.heading_path) for c in chunks)
    assert all(c.page is None for c in chunks)
    assert [c.chunk_idx for c in chunks] == list(range(len(chunks)))
    safety = [c for c in chunks if c.heading_path == ["Manual", "Safety"]]
    assert len(safety) >= 3
    for a, b in zip(safety, safety[1:], strict=False):
        assert_overlap(a.content, b.content)


def test_pdf_numbered_and_caps_headings_across_pages() -> None:
    p1 = f"1 Introduction\n{prose(1500)}\n4 Troubleshooting\n4.1 Spindle faults\n{prose(300)}"
    p2 = f"{prose(1200)}\n4.2 Torque drift\n{prose(400)}\nAPPENDIX A\n{prose(200)}"
    chunks = split_pages([ExtractedPage(1, p1), ExtractedPage(2, p2)])
    by_path = {(c.page, tuple(c.heading_path)) for c in chunks}
    assert (1, ("1 Introduction",)) in by_path
    assert (1, ("4 Troubleshooting", "4.1 Spindle faults")) in by_path
    # heading state carries over the page break
    assert (2, ("4 Troubleshooting", "4.1 Spindle faults")) in by_path
    assert (2, ("4 Troubleshooting", "4.2 Torque drift")) in by_path
    assert (2, ("APPENDIX A",)) in by_path
    assert all(c.page in (1, 2) for c in chunks)
    # numbered list items are not headings
    items = split_pages([ExtractedPage(1, "1 Setup\n1. Remove the cover.\n2. Open the valve.")])
    assert items[0].heading_path == ["1 Setup"]


def test_pdf_outline_used_when_supplied() -> None:
    pages = [ExtractedPage(1, prose(300)), ExtractedPage(2, prose(300))]
    outline = [OutlineEntry(1, 1, "Part A"), OutlineEntry(2, 2, "A.1 Detail")]
    chunks = split_pages(pages, outline)
    assert chunks[0].heading_path == ["Part A"]
    assert chunks[1].heading_path == ["Part A", "A.1 Detail"]


def test_sizes_overlap_and_page_boundaries() -> None:
    pages = [ExtractedPage(i, prose(4000)) for i in (1, 2, 3)]
    chunks = split_pages(pages)
    for c in chunks:
        assert c.content.strip() == c.content
        assert c.char_count <= MAX_CHARS
    for page in (1, 2, 3):
        group = [c for c in chunks if c.page == page]
        assert len(group) >= 4
        for a, b in zip(group, group[1:], strict=False):
            assert MIN_CHARS <= a.char_count
            assert_overlap(a.content, b.content)
    # no chunk spans a page: first chunk of each page has no carried-over overlap
    firsts = [next(c for c in chunks if c.page == p) for p in (1, 2, 3)]
    assert all(f.content.startswith("Check the coolant") for f in firsts)


def test_oversized_unbroken_text_is_hard_split() -> None:
    chunks = split_pages([ExtractedPage(1, "x" * 3000)])
    assert len(chunks) >= 3
    assert all(0 < c.char_count <= MAX_CHARS for c in chunks)


def test_empty_input_yields_no_chunks() -> None:
    assert split_pages([]) == []
    assert split_pages([ExtractedPage(1, "  \n\n "), ExtractedPage(None, "# Only heading")]) == []


def test_random_text_never_yields_empty_or_oversized_chunks() -> None:
    rng = random.Random(1234)
    words = [
        "torque",
        "Valve.",
        "A",
        "ALARM",
        "4.2",
        "x" * 40,
        "line!",
        "# H",
        "\n",
        "\n\n",
        "1 Intro\n",
    ]
    for _ in range(200):
        n = rng.randint(0, 600)
        text = " ".join(rng.choice(words) for _ in range(n))
        pages = [
            ExtractedPage(i + 1, text[i::2]) if rng.random() < 0.7 else ExtractedPage(None, text)
            for i in range(rng.randint(1, 3))
        ]
        chunks = split_pages(pages)
        for c in chunks:
            assert c.content.strip(), "empty chunk"
            assert c.char_count <= MAX_CHARS
        assert [c.chunk_idx for c in chunks] == list(range(len(chunks)))
