"""Versioned core prompt templates (domain-agnostic). Domain wording lives in domain/<id>/prompts.

Files are named `<name>_<version>.md`; callers ask for an explicit version so a prompt change is
a new file (and a new cache key), never a silent edit.
"""

from functools import cache
from pathlib import Path

_DIR = Path(__file__).parent


@cache
def load_prompt(name: str, version: str = "v1") -> str:
    return (_DIR / f"{name}_{version}.md").read_text(encoding="utf-8").strip()
