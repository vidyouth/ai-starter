"""Versioned core prompt templates (domain-agnostic). Domain wording lives in domain/<id>/prompts.

Files are named `<name>_<version>.md`; callers ask for an explicit version so a prompt change is
a new file (and a new cache key), never a silent edit.

Templates use `{placeholder}` slots filled by plain string replacement (not `str.format`), so the
literal JSON braces inside a template stay untouched. A template may hold a system part and a user
part separated by a line `---USER---`; untrusted text (evidence, history) belongs to the user part.
"""

import re
from functools import cache
from pathlib import Path

_DIR = Path(__file__).parent
USER_SEPARATOR = "---USER---"
_SLOT = re.compile(r"\{([a-z_]+)\}")


@cache
def load_prompt(name: str, version: str = "v1") -> str:
    return (_DIR / f"{name}_{version}.md").read_text(encoding="utf-8").strip()


def placeholders(template: str) -> set[str]:
    """Names of the `{slot}` placeholders in a template."""
    return set(_SLOT.findall(template))


def fill(template: str, **values: str) -> str:
    """Replace every `{slot}` with its value. A missing value raises, so a prompt never ships
    with a raw placeholder; replaced values are not re-scanned (evidence cannot inject slots)."""
    missing = placeholders(template) - values.keys()
    if missing:
        raise KeyError(f"missing prompt values: {sorted(missing)}")
    return _SLOT.sub(
        lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), template
    )


def render_pair(name: str, version: str = "v1", **values: str) -> tuple[str, str]:
    """(system, user) texts of a two-part template, with all slots filled."""
    system, sep, user = load_prompt(name, version).partition(USER_SEPARATOR)
    if not sep:
        raise ValueError(f"prompt {name}_{version} has no {USER_SEPARATOR} section")
    return fill(system.strip(), **_subset(system, values)), fill(
        user.strip(), **_subset(user, values)
    )


def _subset(part: str, values: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in values.items() if k in placeholders(part)}
