"""Command line: fdtl fetch | ingest | docs | search | ask | find | eval | why | serve."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import textwrap

from . import config, db


def _as_of(value: str | None, today: dt.date) -> dt.date | None:
    if value in (None, "today"):
        return today
    if value == "all":
        return None
    return dt.date.fromisoformat(value)


def cmd_fetch(args) -> int:
    from .sources import fetch, load_sources

    failed = 0
    for source in load_sources():
        try:
            print(f"{fetch(source):<10} {source.id}")
        except Exception as error:  # noqa: BLE001
            failed += 1
            print(f"{'FAILED':<10} {source.id}: {error}")
    return 1 if failed else 0


def cmd_ingest(args) -> int:
    from .ingest import import_source
    from .sources import load_sources

    db.create_schema()
    for source in load_sources():
        if args.only and source.id not in args.only:
            continue
        result = import_source(source, force=args.force)
        detail = f"{result.passages} passages from {result.pages} pages, {result.ocr_pages} read with OCR"
        print(f"{result.status:<9} {source.id:<28} {detail if result.status == 'imported' else ''}")
    return 0


def cmd_docs(args) -> int:
    with db.connect() as conn:
        rows = conn.execute(
            """select d.id, d.library, d.issued_on, d.in_force_from, d.in_force_to, d.pages, d.ocr_pages,
                      count(p.id) as passages
               from documents d left join passages p on p.document_id = d.id
               group by d.id order by d.library, d.issued_on"""
        ).fetchall()
    for r in rows:
        window = f"{r['in_force_from'] or '?'} .. {r['in_force_to'] or ''}"
        print(
            f"{r['id']:<28} {r['library']:<11} issued {r['issued_on']}  in force {window:<24} "
            f"{r['pages']:>3} pages, {r['ocr_pages']:>2} OCR, {r['passages']:>3} passages"
        )
    return 0


def _print_candidates(result, limit: int) -> None:
    print(
        f"{'rerank':>6} {'fused':>5} {'kw':>4} {'vec':>4}  passage                         page  section  text"
    )
    shown = sorted(result.candidates, key=lambda c: (c.rerank_rank or 999, c.fused_rank or 999))[:limit]
    sent = {c.passage_id for c in result.selected}
    for c in shown:
        mark = "*" if c.passage_id in sent else " "
        snippet = c.text.replace("\n", " ")[:70]
        print(
            f"{c.rerank_rank or '-':>6}{mark}{c.fused_rank or '-':>5} {c.keyword_rank or '-':>4} {c.vector_rank or '-':>4}  "
            f"{c.passage_id:<30} {c.page_start:>4}  {c.section or '':<7}  {snippet}"
        )
    print("(* = sent to the model)")


def cmd_search(args) -> int:
    from .search import search

    result = search(args.query, _as_of(args.as_of, dt.date.today()))
    _print_candidates(result, args.limit)
    return 0


def cmd_ask(args) -> int:
    from .answer import answer, has_api_credentials
    from .evaluate import find_saved_answer
    from .search import search
    from .trace import save_trace

    today = dt.date.today()
    result = search(args.question, _as_of(args.as_of, today))
    if has_api_credentials():
        ans = answer(result, today)
    else:
        saved = find_saved_answer(result.query, result.as_of)
        if saved is None:
            print(
                "No ANTHROPIC_API_KEY is set and there is no saved answer for this question; search results:\n"
            )
            _print_candidates(result, 8)
            return 1
        ans, run_name = saved
        print(f"(no API key: saved answer from eval run '{run_name}', {ans.model})\n")
    path = save_trace(result, ans, today)
    if args.json:
        print(path.read_text(encoding="utf-8"))
        return 0
    print(textwrap.fill(ans.text, 100))
    print()
    for c in ans.citations:
        print(
            f"[{c.number}] {c.short_title}, para {c.section or '-'}, p. {c.page_start}: "
            f'"{c.cited_text[:110].strip()}"'
        )
    print(
        f"\ntrace: {path.relative_to(config.ROOT)}  ({ans.latency_ms:.0f} ms, "
        f"{ans.usage.get('input_tokens')} in / {ans.usage.get('output_tokens')} out tokens)"
    )
    return 0


def cmd_find(args) -> int:
    """Which passages contain a phrase: the first check when an answer misses something."""
    with db.connect() as conn:
        rows = conn.execute(
            """select id, section, page_start, ocr, text from passages
               where regexp_replace(lower(text), '\\s+', ' ', 'g') like '%%' || regexp_replace(lower(%s), '\\s+', ' ', 'g') || '%%'
               order by document_id, seq""",
            (args.phrase,),
        ).fetchall()
    for r in rows:
        print(
            f"{r['id']:<30} p.{r['page_start']:<3} section {r['section'] or '-':<8} {'OCR' if r['ocr'] else ''}"
        )
    if not rows:
        print("No passage contains that phrase.")
    return 0


def cmd_eval(args) -> int:
    from .evaluate import run

    name = args.name or dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = run(
        name,
        with_answers=args.answers,
        today=dt.date.today(),
        only=set(args.only or []) or None,
        saved_answers=args.saved_answers,
    )
    print((folder / "summary.md").read_text(encoding="utf-8"))
    return 0


def cmd_why(args) -> int:
    """Show one eval question's evidence at every stage of a saved run."""
    from .evaluate import RUNS_DIR

    rows = json.loads((RUNS_DIR / args.run / "results.json").read_text(encoding="utf-8"))
    row = next((r for r in rows if r["id"] == args.id), None)
    if row is None:
        print(f"No question {args.id} in run {args.run}")
        return 1
    trace = json.loads((RUNS_DIR / args.run / "traces" / f"{args.id}.json").read_text(encoding="utf-8"))
    print(f"{row['id']}: {row['question']}  (as of {row['as_of']})\n")
    for label, ids in row["evidence"].items():
        print(f"evidence  {label}\n          found in passages: {', '.join(ids) or 'NONE'}")
    wanted = {pid for ids in row["evidence"].values() for pid in ids}
    print()
    for c in trace["candidates"]:
        if c["passage_id"] in wanted:
            print(
                f"  {c['passage_id']}: keyword #{c['keyword_rank']}, vector #{c['vector_rank']}, "
                f"fused #{c['fused_rank']}, rerank #{c['rerank_rank']} (score {c['rerank_score']})"
            )
    print(f"\nsent to model: {', '.join(trace['sent_to_model'])}")
    if trace.get("answer"):
        print(
            f"cited: {', '.join(sorted({c['passage_id'] for c in trace['answer']['citations']})) or 'nothing'}"
        )
        print("\n" + textwrap.fill(trace["answer"]["text"], 100))
    print(f"\nfirst stage where the evidence was lost: {row['first_failure'] or 'none (passed)'}")
    return 0


def cmd_serve(args) -> int:
    import uvicorn

    uvicorn.run("fdtl.api:app", host="127.0.0.1", port=args.port, reload=False)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fdtl", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("fetch", help="download the source files listed in corpus/sources.yaml").set_defaults(
        func=cmd_fetch
    )

    p = sub.add_parser("ingest", help="import the source files (skips files already imported)")
    p.add_argument("--force", action="store_true", help="re-import even if the file is unchanged")
    p.add_argument("--only", nargs="*", help="document ids to import")
    p.set_defaults(func=cmd_ingest)

    sub.add_parser("docs", help="list imported documents").set_defaults(func=cmd_docs)

    for name, func, help_text in (
        ("search", cmd_search, "show every search stage for a query"),
        ("ask", cmd_ask, "answer a question with citations"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("question" if name == "ask" else "query")
        p.add_argument("--as-of", help="YYYY-MM-DD, 'today' (default) or 'all' for every version")
        if name == "search":
            p.add_argument("--limit", type=int, default=15)
        else:
            p.add_argument("--json", action="store_true", help="print the full trace")
        p.set_defaults(func=func)

    p = sub.add_parser("find", help="which passages contain a phrase")
    p.add_argument("phrase")
    p.set_defaults(func=cmd_find)

    p = sub.add_parser("eval", help="run the labelled questions")
    p.add_argument("--answers", action="store_true", help="also ask the model (needs ANTHROPIC_API_KEY)")
    p.add_argument(
        "--saved-answers",
        action="store_true",
        help="score the replies saved in eval/runs/<name>/answers/ (written by a Claude session from the prompts/ files)",
    )
    p.add_argument("--name", help="run name (default: timestamp)")
    p.add_argument("--only", nargs="*", help="question ids")
    p.set_defaults(func=cmd_eval)

    p = sub.add_parser("why", help="trace one question of a saved eval run")
    p.add_argument("run")
    p.add_argument("id")
    p.set_defaults(func=cmd_why)

    p = sub.add_parser("serve", help="run the web app")
    p.add_argument("--port", type=int, default=8710)
    p.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
