"""Hybrid retrieval: keyword search and vector search, fused, then reranked.

Every stage's ranking is kept on each candidate, so a bad answer can be traced to the stage
where the right passage was lost.
"""

from __future__ import annotations

import datetime as dt
import time
from dataclasses import asdict, dataclass, field

from . import config, db
from .models import embed_query, rerank_scores

RRF_K = 60

_COLUMNS = """
    p.id as passage_id, p.document_id, p.section, p.heading, p.page_start, p.page_end, p.page_revision, p.text, p.ocr,
    d.short_title, d.title, d.library, d.version_label, d.issued_on, d.in_force_from, d.in_force_to,
    d.superseded_by, d.file_name, d.url
"""

# A document is searchable on a date if it had been issued (or come into force) by then and had not
# been replaced. With no date, every version is searchable.
# The date filter chooses which version of a rule applies. Statements (government releases,
# Parliament answers) are not versions of a rule, and one issued later can describe what applied
# earlier, so they are always searchable; their issue date goes into the title the model sees.
STATEMENT_LIBRARIES = ("government", "parliament")
_IN_FORCE = f"""
    (%(as_of)s::date is null or d.library in {STATEMENT_LIBRARIES!r} or (
        coalesce(d.in_force_from, d.issued_on) <= %(as_of)s::date
        and (d.in_force_to is null or d.in_force_to > %(as_of)s::date)))
"""


@dataclass
class Candidate:
    passage_id: str
    document_id: str
    short_title: str
    title: str
    library: str
    version_label: str | None
    issued_on: dt.date | None
    in_force_from: dt.date | None
    in_force_to: dt.date | None
    superseded_by: str | None
    section: str | None
    heading: str | None
    page_start: int
    page_end: int
    page_revision: str | None
    text: str
    ocr: bool
    file_name: str
    url: str
    keyword_rank: int | None = None
    keyword_score: float | None = None
    vector_rank: int | None = None
    vector_score: float | None = None
    fused_rank: int | None = None
    fused_score: float = 0.0
    rerank_rank: int | None = None
    rerank_score: float | None = None

    def to_json(self) -> dict:
        data = asdict(self)
        for key in ("issued_on", "in_force_from", "in_force_to"):
            data[key] = data[key].isoformat() if data[key] else None
        return data


@dataclass
class SearchResult:
    query: str
    as_of: dt.date | None
    candidates: list[Candidate]  # every passage either search returned, in fused order
    selected: list[Candidate]  # what goes to the model, in rerank order
    timings_ms: dict[str, float] = field(default_factory=dict)


def keyword_search(conn, query: str, as_of: dt.date | None, limit: int) -> list[dict]:
    """Postgres full-text search, any-word match, ranked by cover density (rewards terms close together)."""
    return conn.execute(
        f"""
        with q as (
            select to_tsquery('english', coalesce(nullif(array_to_string(array(
                select quote_literal(lexeme) from unnest(tsvector_to_array(to_tsvector('english', %(query)s))) lexeme
            ), ' | '), ''), 'nothingtomatch')) as tsq
        )
        select {_COLUMNS}, ts_rank_cd(p.tsv, q.tsq, 32) as score
        from passages p join documents d on d.id = p.document_id, q
        where p.tsv @@ q.tsq and {_IN_FORCE}
        order by score desc, p.id
        limit %(limit)s
        """,
        {"query": query, "as_of": as_of, "limit": limit},
    ).fetchall()


def vector_search(conn, query_vector, as_of: dt.date | None, limit: int) -> list[dict]:
    conn.execute("set hnsw.ef_search = 200")
    return conn.execute(
        f"""
        select {_COLUMNS}, 1 - (p.embedding <=> %(vector)s) as score
        from passages p join documents d on d.id = p.document_id
        where {_IN_FORCE}
        order by p.embedding <=> %(vector)s, p.id
        limit %(limit)s
        """,
        {"vector": query_vector, "as_of": as_of, "limit": limit},
    ).fetchall()


def _candidate(row: dict) -> Candidate:
    fields = {k: v for k, v in row.items() if k != "score"}
    return Candidate(**fields)


def search(
    query: str,
    as_of: dt.date | None = None,
    candidates: int = config.CANDIDATES,
    keep: int = config.PASSAGES_TO_MODEL,
) -> SearchResult:
    timings: dict[str, float] = {}
    pool: dict[str, Candidate] = {}

    started = time.perf_counter()
    vector = embed_query(query)
    timings["embed_query"] = (time.perf_counter() - started) * 1000

    with db.connect() as conn:
        started = time.perf_counter()
        keyword_rows = keyword_search(conn, query, as_of, candidates)
        timings["keyword"] = (time.perf_counter() - started) * 1000
        started = time.perf_counter()
        vector_rows = vector_search(conn, vector, as_of, candidates)
        timings["vector"] = (time.perf_counter() - started) * 1000

    for rank, row in enumerate(keyword_rows, start=1):
        cand = pool.setdefault(row["passage_id"], _candidate(row))
        cand.keyword_rank, cand.keyword_score = rank, float(row["score"])
        cand.fused_score += 1 / (RRF_K + rank)
    for rank, row in enumerate(vector_rows, start=1):
        cand = pool.setdefault(row["passage_id"], _candidate(row))
        cand.vector_rank, cand.vector_score = rank, float(row["score"])
        cand.fused_score += 1 / (RRF_K + rank)

    fused = sorted(pool.values(), key=lambda c: (-c.fused_score, c.passage_id))
    for rank, cand in enumerate(fused, start=1):
        cand.fused_rank = rank

    to_rerank = fused[:candidates]
    started = time.perf_counter()
    scores = rerank_scores(query, [_rerank_text(c) for c in to_rerank])
    timings["rerank"] = (time.perf_counter() - started) * 1000
    for cand, score in zip(to_rerank, scores, strict=True):
        cand.rerank_score = score
    reranked = sorted(to_rerank, key=lambda c: (-(c.rerank_score or 0.0), c.passage_id))
    for rank, cand in enumerate(reranked, start=1):
        cand.rerank_rank = rank

    return SearchResult(query, as_of, fused, reranked[:keep], timings)


def _rerank_text(c: Candidate) -> str:
    return f"{c.heading}\n{c.text}" if c.heading else c.text
