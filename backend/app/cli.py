"""Pack CLI: `uv run python -m app.cli check-domain [--domain ID]`."""

import argparse
import sys

from app.config import get_settings
from app.domain.loader import DomainError, load_domain


def check_domain(domain_id: str) -> int:
    try:
        loaded = load_domain(domain_id)
    except DomainError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1
    p = loaded.pack
    # TODO(stub): SQL EXPLAIN against the DB and returns-vs-columns check land in M2.
    print(
        f"OK: domain {p.id!r} v{p.version}: {len(p.queries)} queries, {len(p.kpis)} kpis, "
        f"{len(p.charts)} charts, {len(p.entities)} entities (schema check only)"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    cd = sub.add_parser("check-domain", help="validate domain/<id>/ without starting the server")
    cd.add_argument("--domain", default=None, help="pack id (default: DOMAIN setting)")
    args = parser.parse_args(argv)
    if args.command == "check-domain":
        return check_domain(args.domain or get_settings().domain)
    return 2


if __name__ == "__main__":
    sys.exit(main())
