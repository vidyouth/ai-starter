"""Domain isolation: core code must not contain domain-pack terms (forbidden_in_core).

Terms come from the loaded pack, never hard-coded here. Comments and docstrings count.
"""

import re
from pathlib import Path

from app.domain.loader import load_domain

REPO = Path(__file__).resolve().parents[2]
SCANS: list[tuple[Path, set[str]]] = [
    (REPO / "backend" / "app", {".py", ".md", ".txt", ".j2", ".jinja", ".yaml", ".yml"}),
    (REPO / "frontend" / "src", {".ts", ".tsx", ".css"}),
]
SKIP_DIRS = {"node_modules", "dist", "build", "__pycache__", ".vite", "coverage"}


def _files() -> list[Path]:
    out: list[Path] = []
    for root, exts in SCANS:
        for p in root.rglob("*"):
            if p.is_file() and p.suffix in exts and not SKIP_DIRS & set(p.relative_to(root).parts):
                out.append(p)
    return sorted(out)


def _pattern(term: str) -> re.Pattern[str]:
    # Word boundary on both ends; spaces in a term match any whitespace run.
    body = r"\s+".join(re.escape(w) for w in term.split())
    return re.compile(rf"\b{body}\b", re.IGNORECASE)


def _rel(f: Path) -> str:
    return f.relative_to(REPO).as_posix() if f.is_relative_to(REPO) else f.as_posix()


def find_hits(files: list[Path], terms: list[str]) -> list[str]:
    pats = [(t, _pattern(t)) for t in terms]
    hits: list[str] = []
    for f in files:
        for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for term, pat in pats:
                if pat.search(line):
                    hits.append(f"{_rel(f)}:{n}:{term}")
    return hits


def test_core_has_no_domain_terms() -> None:
    terms = load_domain("manufacturing").pack.forbidden_in_core
    assert terms, "pack declares no forbidden_in_core terms"
    files = _files()
    assert files, "scan found no files"
    hits = find_hits(files, terms)
    assert not hits, "domain terms leaked into core:\n" + "\n".join(hits)


def test_scanner_catches_a_leak(tmp_path: Path) -> None:
    terms = load_domain("manufacturing").pack.forbidden_in_core
    f = tmp_path / "x.py"
    f.write_text(f"# a {terms[0]} here\n", encoding="utf-8")
    assert find_hits([f], terms)
