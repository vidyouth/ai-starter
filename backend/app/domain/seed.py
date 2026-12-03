"""Generic seed plumbing: load the pack's seed module and run it in one transaction.

The pack owns the content (domain/<id>/seed/); this file only knows the contract
(ARCHITECTURE section 6): `async def reset(conn)` and
`async def seed(conn, rng, anchor) -> SeedReport`.
"""

import importlib
import importlib.util
import random
import sys
from datetime import UTC, datetime
from types import ModuleType
from typing import Any

from pydantic import BaseModel, Field

from app.domain.loader import DomainError, LoadedDomain


class SeedReport(BaseModel):
    """Row counts plus the headline story numbers a pack wants to show after seeding."""

    anchor: datetime
    counts: dict[str, int] = Field(default_factory=dict)
    headline: dict[str, str] = Field(default_factory=dict)

    def render(self) -> str:
        lines = [f"SeedReport (anchor {self.anchor.isoformat()})", "  row counts:"]
        lines += [f"    {k}: {v}" for k, v in self.counts.items()]
        lines.append("  headline numbers:")
        lines += [f"    {k}: {v}" for k, v in self.headline.items()]
        return "\n".join(lines)


def default_anchor(now: datetime | None = None) -> datetime:
    """now() truncated to the hour (UTC), so seeded data always looks recent."""
    return (now or datetime.now(UTC)).astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def parse_anchor(raw: str) -> datetime:
    """ISO-8601 timestamp; a naive value is taken as UTC."""
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as e:
        raise DomainError(f"invalid --anchor {raw!r}: expected e.g. 2026-12-08T09:00:00Z") from e
    return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).astimezone(UTC)


def load_seed_module(loaded: LoadedDomain) -> ModuleType:
    """Import domain/<id>/seed/seed.py as part of a private package, so it may use relative
    imports for sibling content modules without touching sys.path."""
    seed_dir = loaded.root / "seed"
    init = seed_dir / "__init__.py"
    if not (seed_dir / "seed.py").is_file() or not init.is_file():
        raise DomainError(f"pack {loaded.pack.id!r} has no seed/seed.py: {seed_dir}")
    pkg_name = f"_pack_{loaded.pack.id}_seed"
    if pkg_name not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            pkg_name, init, submodule_search_locations=[str(seed_dir)]
        )
        if spec is None or spec.loader is None:
            raise DomainError(f"cannot load seed package from {seed_dir}")
        pkg = importlib.util.module_from_spec(spec)
        sys.modules[pkg_name] = pkg
        spec.loader.exec_module(pkg)
    mod = importlib.import_module(f"{pkg_name}.seed")
    for fn in ("seed", "reset"):
        if not callable(getattr(mod, fn, None)):
            raise DomainError(f"seed/seed.py must define {fn}()")
    return mod


async def run_seed(pool: Any, loaded: LoadedDomain, *, reset: bool, anchor: datetime) -> SeedReport:
    """reset (optional) + seed in ONE transaction: a failure leaves the old data untouched."""
    mod = load_seed_module(loaded)
    rng = random.Random(loaded.pack.seed.random_seed)
    async with pool.connection() as conn, conn.transaction():
        if reset:
            await mod.reset(conn)
        return await mod.seed(conn, rng, anchor)
