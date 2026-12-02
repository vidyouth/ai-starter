"""Pack CLI: `uv run python -m app.cli check-domain [--domain ID]`."""

import argparse
import asyncio
import sys
from pathlib import Path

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


def _expand_paths(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            out.extend(
                sorted(f for f in p.iterdir() if f.suffix.lower() in {".pdf", ".md", ".txt"})
            )
        else:
            out.append(p)
    return out


def domain_doc_files(domain_id: str) -> list[Path]:
    """Files under domain/<id>/docs/. A .md with a same-stem .pdf is the PDF's source: skipped."""
    loaded = load_domain(domain_id)
    files = _expand_paths([str(loaded.root / "docs")])
    pdf_stems = {f.stem for f in files if f.suffix.lower() == ".pdf"}
    return [f for f in files if not (f.suffix.lower() == ".md" and f.stem in pdf_stems)]


async def ingest(paths: list[str]) -> int:
    """Ingest files (or each .pdf/.md/.txt in a directory) as source=seed; sha256-idempotent."""
    from app.ai.factory import build_embedder
    from app.db.pool import create_pool
    from app.db.repos.documents import ChunksRepo, DocumentsRepo
    from app.services.ingest.extract import IngestError
    from app.services.ingest.pipeline import ingest_seed_file

    s = get_settings()
    pool = create_pool(s.database_url)
    if pool is None:
        print("FAIL: DATABASE_URL not set", file=sys.stderr)
        return 1
    files = _expand_paths(paths)
    if not files:
        print("FAIL: no files to ingest", file=sys.stderr)
        return 1
    embedder = build_embedder(s)
    await pool.open(wait=True)
    failures = 0
    try:
        docs, chunks = DocumentsRepo(pool), ChunksRepo(pool)
        for f in files:
            try:
                outcome, doc = await ingest_seed_file(
                    str(f),
                    docs=docs,
                    chunks=chunks,
                    embedder=embedder,
                    embedding_model=s.embedding_model,
                )
            except (IngestError, OSError) as e:
                print(f"FAIL {f.name}: {e}", file=sys.stderr)
                failures += 1
                continue
            line = f"{outcome} {f.name}: slug={doc['slug']} status={doc['status']} "
            line += f"chunks={doc['chunk_count']}"
            if doc["status"] == "failed":
                failures += 1
                line += f" error={doc['error']}"
            print(line)
    finally:
        await pool.close()
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    cd = sub.add_parser("check-domain", help="validate domain/<id>/ without starting the server")
    cd.add_argument("--domain", default=None, help="pack id (default: DOMAIN setting)")
    ig = sub.add_parser("ingest", help="ingest .pdf/.md/.txt files (source=seed, idempotent)")
    ig.add_argument("paths", nargs="*", help="files or directories")
    ig.add_argument(
        "--domain",
        nargs="?",
        const="",
        default=None,
        metavar="ID",
        help="ingest domain/<ID>/docs/ (ID defaults to the DOMAIN setting)",
    )
    args = parser.parse_args(argv)
    if args.command == "check-domain":
        return check_domain(args.domain or get_settings().domain)
    if args.command == "ingest":
        if sys.platform == "win32":  # psycopg async cannot run on the ProactorEventLoop
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        paths = list(args.paths)
        if args.domain is not None:
            try:
                paths += [str(f) for f in domain_doc_files(args.domain or get_settings().domain)]
            except DomainError as e:
                print(f"FAIL: {e}", file=sys.stderr)
                return 1
        if not paths:
            parser.error("ingest needs paths or --domain")
        return asyncio.run(ingest(paths))
    return 2


if __name__ == "__main__":
    sys.exit(main())
