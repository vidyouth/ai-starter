"""Pack CLI: `uv run python -m app.cli check-domain [--domain ID]`."""

import argparse
import asyncio
import re
import sys
from pathlib import Path

from app.config import get_settings
from app.domain.loader import DomainError, load_domain
from app.domain.models import DomainPack


def check_domain(domain_id: str, no_db: bool = False) -> int:
    """Schema check (always) plus EXPLAIN of every query against the DB (unless --no-db)."""
    try:
        loaded = load_domain(domain_id)
    except DomainError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1
    p = loaded.pack
    summary = (
        f"domain {p.id!r} v{p.version}: {len(p.queries)} queries, {len(p.kpis)} kpis, "
        f"{len(p.charts)} charts, {len(p.entities)} entities"
    )
    if no_db:
        print(f"OK: {summary} (schema check only, --no-db)")
        return 0
    if sys.platform == "win32":  # psycopg async cannot run on the ProactorEventLoop
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    return asyncio.run(_check_domain_db(loaded.pack, summary))


async def _check_domain_db(pack: DomainPack, summary: str) -> int:
    from app.db.pool import create_pool
    from app.domain.check import check_pack_against_db

    pool = create_pool(get_settings().database_url)
    if pool is None:
        print("FAIL: DATABASE_URL not set (use --no-db for the schema check only)", file=sys.stderr)
        return 1
    try:
        await pool.open(wait=True, timeout=10)
        errors = await check_pack_against_db(pool, pack)
    except Exception as e:  # class name only: driver messages can echo the connection string
        print(f"FAIL: cannot reach the database ({type(e).__name__})", file=sys.stderr)
        return 1
    finally:
        await pool.close()
    if errors:
        for err in errors:
            print(f"FAIL: {err}", file=sys.stderr)
        return 1
    print(f"OK: {summary}; EXPLAINed {len(pack.queries)} queries, returns match columns")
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


async def seed_command(domain_id: str, reset: bool, anchor_raw: str | None, skip_docs: bool) -> int:
    """Seed the pack's domain tables (optionally after --reset), then ingest its manuals."""
    from app.db.pool import create_pool
    from app.domain.seed import default_anchor, parse_anchor, run_seed

    try:
        loaded = load_domain(domain_id)
        anchor = parse_anchor(anchor_raw) if anchor_raw else default_anchor()
    except DomainError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1
    pool = create_pool(get_settings().database_url)
    if pool is None:
        print("FAIL: DATABASE_URL not set", file=sys.stderr)
        return 1
    try:
        await pool.open(wait=True, timeout=10)
        report = await run_seed(pool, loaded, reset=reset, anchor=anchor)
    except DomainError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1
    except Exception as e:  # class name only: driver messages can echo the connection string
        print(f"FAIL: seed rolled back ({type(e).__name__}: {str(e)[:200]})", file=sys.stderr)
        return 1
    finally:
        await pool.close()
    print(report.render())
    if skip_docs:
        return 0
    return await ingest([str(f) for f in domain_doc_files(domain_id)])


def _percentile(values: list[float], q: float) -> float:
    s = sorted(values)
    pos = q * (len(s) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def propose_thresholds(answerable: list[float], off_topic: list[float]) -> tuple[float, float]:
    """Pure: (min, strong) from the top-1 similarity of each question.

    min = midpoint between the highest off-topic max and the 20th percentile of answerable maxes
    when they are separated (so >= 80 % of answerable pass), else just above the off-topic max.
    strong = median of the answerable maxes, never below min."""
    off_hi = max(off_topic)
    p20 = _percentile(answerable, 0.2)
    lo = round((off_hi + p20) / 2, 2) if p20 > off_hi else round(off_hi + 0.01, 2)
    strong = max(round(_percentile(answerable, 0.5), 2), lo)
    return lo, strong


def write_retrieval_thresholds(yaml_path: Path, min_sim: float, strong: float) -> None:
    """Rewrite only the `retrieval:` line of domain.yaml (keeps the rest byte-identical)."""
    text = yaml_path.read_text(encoding="utf-8")
    pat = re.compile(
        r"(retrieval:\s*\{[^}]*?)min_similarity:\s*[\d.]+,\s*strong_similarity:\s*[\d.]+"
    )
    new_text, n = pat.subn(
        lambda m: f"{m.group(1)}min_similarity: {min_sim}, strong_similarity: {strong}", text
    )
    if n != 1:
        raise DomainError(f"could not find the retrieval thresholds line in {yaml_path}")
    new_text = re.sub(r"[ \t]*# TODO\(stub\): thresholds are placeholders[^\n]*\n", "", new_text)
    yaml_path.write_text(new_text, encoding="utf-8")


async def calibrate_retrieval(domain_id: str, write: bool) -> int:
    """Embed the pack's calibration questions, print top-1 similarity per question, propose
    thresholds, and (with --write) store them in domain.yaml. Read-only on the database."""
    import yaml

    from app.ai.factory import build_embedder
    from app.db.pool import create_pool
    from app.db.repos.documents import ChunksRepo

    try:
        loaded = load_domain(domain_id)
        qs = yaml.safe_load((loaded.root / "calibration_questions.yaml").read_text("utf-8"))
        answerable, off_topic = list(qs["answerable"]), list(qs["off_topic"])
    except (DomainError, OSError, KeyError, TypeError, yaml.YAMLError) as e:
        print(f"FAIL: calibration questions: {e}", file=sys.stderr)
        return 1
    s = get_settings()
    pool = create_pool(s.database_url)
    if pool is None:
        print("FAIL: DATABASE_URL not set", file=sys.stderr)
        return 1
    embedder = build_embedder(s)
    k = loaded.pack.agent.retrieval.top_k
    await pool.open(wait=True)
    maxes: dict[str, list[float]] = {"answerable": [], "off_topic": []}
    try:
        repo = ChunksRepo(pool)
        for group, questions in (("answerable", answerable), ("off_topic", off_topic)):
            print(f"-- {group}")
            for q in questions:
                [vec] = await embedder.embed([q], task="query")
                rows = await repo.search(vec, embedding_model=embedder.model, k=k)
                top = float(rows[0]["similarity"]) if rows else 0.0
                maxes[group].append(top)
                print(f"  {top:.3f}  {q}  -> {rows[0]['doc_slug'] if rows else '-'}")
    except Exception as e:  # missing key / persistent 429: skip with a note, change nothing
        print(f"SKIPPED: embedding or search failed ({type(e).__name__}: {e})", file=sys.stderr)
        return 1
    finally:
        await pool.close()
    a, o = maxes["answerable"], maxes["off_topic"]
    lo, strong = propose_thresholds(a, o)
    pass_a = sum(1 for x in a if x >= lo)
    print(
        f"answerable max-sim: min {min(a):.3f} p20 {_percentile(a, 0.2):.3f} "
        f"median {_percentile(a, 0.5):.3f} max {max(a):.3f}"
    )
    print(f"off-topic  max-sim: min {min(o):.3f} median {_percentile(o, 0.5):.3f} max {max(o):.3f}")
    print(f"proposed min_similarity={lo} strong_similarity={strong}")
    ok_off = all(x < lo for x in o)
    print(
        f"off-topic all < min: {ok_off}; answerable >= min: {pass_a}/{len(a)} "
        f"({pass_a / len(a):.0%})"
    )
    met = ok_off and pass_a / len(a) >= 0.8
    print("TARGETS MET" if met else "TARGETS NOT MET (thresholds not written)")
    if met and write:
        write_retrieval_thresholds(loaded.root / "domain.yaml", lo, strong)
        print("domain.yaml updated")
    return 0 if met else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    cd = sub.add_parser("check-domain", help="validate domain/<id>/ without starting the server")
    cd.add_argument("--domain", default=None, help="pack id (default: DOMAIN setting)")
    cd.add_argument("--no-db", action="store_true", help="schema check only, skip EXPLAIN")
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
    sd = sub.add_parser("seed", help="seed the pack's domain data and ingest its manuals")
    sd.add_argument("--domain", default=None, help="pack id (default: DOMAIN setting)")
    sd.add_argument("--reset", action="store_true", help="delete domain tables (not docs)")
    sd.add_argument("--anchor", default=None, help="fixed 'now', ISO-8601 (default: hour)")
    sd.add_argument("--skip-docs", action="store_true", help="do not ingest the manuals")
    cr = sub.add_parser(
        "calibrate-retrieval", help="measure similarity distribution, set thresholds"
    )
    cr.add_argument("--domain", default=None, help="pack id (default: DOMAIN setting)")
    cr.add_argument("--write", action="store_true", help="write thresholds into domain.yaml")
    args = parser.parse_args(argv)
    if args.command == "check-domain":
        return check_domain(args.domain or get_settings().domain, args.no_db)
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
    if args.command == "seed":
        if sys.platform == "win32":
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        return asyncio.run(
            seed_command(
                args.domain or get_settings().domain, args.reset, args.anchor, args.skip_docs
            )
        )
    if args.command == "calibrate-retrieval":
        if sys.platform == "win32":
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        return asyncio.run(calibrate_retrieval(args.domain or get_settings().domain, args.write))
    return 2


if __name__ == "__main__":
    sys.exit(main())
