"""Load and validate a domain pack from domain/<id>/ (generic, no domain content)."""

from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import ValidationError

from app.domain.models import DomainPack

DEFAULT_DOMAIN_ROOT = Path(__file__).resolve().parents[3] / "domain"


class DomainError(Exception):
    """The pack is missing or invalid; the message is safe to print."""


@dataclass(frozen=True)
class LoadedDomain:
    pack: DomainPack
    root: Path
    prompts: dict[str, str]  # persona / planner_hints / refusal -> file text


def load_domain(domain_id: str, root: Path | None = None) -> LoadedDomain:
    pack_dir = (root or DEFAULT_DOMAIN_ROOT) / domain_id
    yaml_path = pack_dir / "domain.yaml"
    if not yaml_path.is_file():
        raise DomainError(f"domain.yaml not found: {yaml_path}")
    try:
        raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise DomainError(f"invalid YAML in {yaml_path}: {e}") from e
    if not isinstance(raw, dict):
        raise DomainError(f"{yaml_path} must contain a mapping at top level")
    try:
        pack = DomainPack.model_validate(raw)
    except ValidationError as e:
        raise DomainError(f"invalid domain pack {domain_id!r}:\n{e}") from e
    if pack.id != domain_id:
        raise DomainError(f"pack id {pack.id!r} does not match folder {domain_id!r}")

    prompts: dict[str, str] = {}
    for name, rel in pack.prompts.model_dump().items():
        path = (pack_dir / rel).resolve()
        if not path.is_relative_to(pack_dir.resolve()):
            raise DomainError(f"prompt {name} escapes the pack folder: {rel}")
        if not path.is_file():
            raise DomainError(f"prompt file missing for {name}: {pack_dir / rel}")
        prompts[name] = path.read_text(encoding="utf-8")
    return LoadedDomain(pack=pack, root=pack_dir, prompts=prompts)
