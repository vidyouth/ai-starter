"""Seed manuals: required sections, specs and fault-code coverage (domain content check)."""

from pathlib import Path

from app.cli import domain_doc_files

DOCS = Path(__file__).resolve().parents[2] / "domain" / "manufacturing" / "docs"
CODES = [
    "BRG-01",
    "MOT-01",
    "JAM-01",
    "SEN-01",
    "PNE-01",
    "TRQ-02",
    "VLV-01",
    "GLU-01",
    "VFD-01",
    "PLC-01",
]


def _all_md() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in DOCS.glob("*.md"))


def test_every_failure_code_in_a_fault_table() -> None:
    rows = [ln for ln in _all_md().splitlines() if ln.startswith("| ")]
    for code in CODES:
        assert any(f"| {code} |" in r for r in rows), code


def test_required_sections_and_specs() -> None:
    ct = (DOCS / "ct-200-capper-manual.md").read_text(encoding="utf-8")
    assert "### 4.2 Torque drift" in ct and "### 6.1 Clutch pad replacement" in ct
    assert "1.8-2.2 Nm" in ct
    guide = (DOCS / "line-troubleshooting-loto-guide.md").read_text(encoding="utf-8")
    assert "### 3.4 Compressed air supply" in guide
    for f in DOCS.glob("*.md"):
        assert "SYNTHETIC" in f.read_text(encoding="utf-8")[:300]


def test_domain_files_prefer_pdf_over_its_md_source() -> None:
    names = sorted(f.name for f in domain_doc_files("manufacturing"))
    assert "cv-100-conveyor-vfd-manual.pdf" in names
    assert "cv-100-conveyor-vfd-manual.md" not in names
    assert len(names) == 4
