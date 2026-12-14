"""Labelled questions: check that the right passage is found, sent, cited, and that the answer says the right thing.

Each question in eval/questions.yaml names its evidence by document id and a phrase from the
source text, not by passage id, so the labels survive re-chunking. For every question the
evaluator reports the first stage where the evidence was lost:

  extraction  the phrase is in no passage (text layer, OCR or chunking lost it)
  retrieval   neither keyword nor vector search returned it in their top candidates
  fusion      a search returned it, but too low in the combined list to reach the reranker
  rerank     it was retrieved but the reranker did not put it in the passages sent to the model
  citation    it was sent but the answer did not cite it
  answer      the evidence was cited but the answer text is missing a required fact or states a wrong one
"""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import config, db
from .answer import Answer, answer
from .search import SearchResult, search
from .trace import trace_dict

QUESTIONS_FILE = config.ROOT / "eval" / "questions.yaml"
RUNS_DIR = config.ROOT / "eval" / "runs"


@dataclass
class Question:
    id: str
    question: str
    kind: str
    evidence: list[dict]
    as_of: str = "today"
    answer_must: list[str] = field(default_factory=list)
    answer_must_not: list[str] = field(default_factory=list)
    note: str | None = None

    def as_of_date(self, today: dt.date) -> dt.date | None:
        if self.as_of == "today":
            return today
        if self.as_of == "all":
            return None
        return dt.date.fromisoformat(str(self.as_of))


def load_questions(path: Path = QUESTIONS_FILE) -> list[Question]:
    questions = [Question(**q) for q in yaml.safe_load(path.read_text(encoding="utf-8"))]
    ids = [q.id for q in questions]
    if len(ids) != len(set(ids)):
        raise ValueError("questions.yaml has a repeated id")
    return questions


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def evidence_passages(conn, question: Question) -> dict[str, list[str]]:
    """For each evidence item, the passage ids whose text contains its phrase (whitespace-insensitive)."""
    found: dict[str, list[str]] = {}
    for item in question.evidence:
        rows = conn.execute(
            "select id, text from passages where document_id = %s order by seq", (item["doc"],)
        ).fetchall()
        phrase = _squash(item["contains"])
        found[f"{item['doc']}: {item['contains']}"] = [r["id"] for r in rows if phrase in _squash(r["text"])]
    return found


def _best(ranks: list[int | None]) -> int | None:
    known = [r for r in ranks if r is not None]
    return min(known) if known else None


def score_question(
    question: Question, result: SearchResult, ans: Answer | None, evidence: dict[str, list[str]]
) -> dict:
    wanted = {pid for ids in evidence.values() for pid in ids}
    by_id = {c.passage_id: c for c in result.candidates}
    hits = [by_id[p] for p in wanted if p in by_id]
    sent = [c.passage_id for c in result.selected]
    stages = {
        "keyword_rank": _best([c.keyword_rank for c in hits]),
        "vector_rank": _best([c.vector_rank for c in hits]),
        "fused_rank": _best([c.fused_rank for c in hits]),
        "rerank_rank": _best([c.rerank_rank for c in hits]),
        "sent": any(p in wanted for p in sent),
    }
    row: dict = {
        "id": question.id,
        "kind": question.kind,
        "question": question.question,
        "as_of": result.as_of.isoformat() if result.as_of else "all versions",
        "evidence": evidence,
        **stages,
    }
    if not question.evidence:
        # A question the library cannot answer: the only check is that the answer says so.
        row["first_failure"] = None
    elif not wanted:
        row["first_failure"] = "extraction"
    elif stages["keyword_rank"] is None and stages["vector_rank"] is None:
        row["first_failure"] = "retrieval"
    elif stages["rerank_rank"] is None:
        row["first_failure"] = "fusion"
    elif not stages["sent"]:
        row["first_failure"] = "rerank"
    else:
        row["first_failure"] = None

    if ans is not None:
        text = ans.text
        cited = {c.passage_id for c in ans.citations}
        row["cited_evidence"] = bool(cited & wanted)
        row["cited_other"] = sorted(cited - wanted)
        row["missing"] = [p for p in question.answer_must if not re.search(p, text, re.I)]
        row["wrong"] = [p for p in question.answer_must_not if re.search(p, text, re.I)]
        row["answer"] = text
        if row["first_failure"] is None:
            if question.evidence and not row["cited_evidence"]:
                row["first_failure"] = "citation"
            elif row["missing"] or row["wrong"]:
                row["first_failure"] = "answer"
    row["passed"] = row["first_failure"] is None
    return row


def run(name: str, with_answers: bool, today: dt.date, only: set[str] | None = None) -> Path:
    questions = [q for q in load_questions() if not only or q.id in only]
    folder = RUNS_DIR / name
    (folder / "traces").mkdir(parents=True, exist_ok=True)
    rows = []
    for question in questions:
        result = search(question.question, question.as_of_date(today))
        ans = answer(result, today) if with_answers else None
        with db.connect() as conn:
            evidence = evidence_passages(conn, question)
        row = score_question(question, result, ans, evidence)
        rows.append(row)
        (folder / "traces" / f"{question.id}.json").write_text(
            json.dumps(trace_dict(result, ans, today), indent=2, ensure_ascii=False), encoding="utf-8"
        )
        mark = "ok " if row["passed"] else (row["first_failure"] or "?")[:10].ljust(10)
        print(
            f"{mark:<10} {question.id:<28} kw={row['keyword_rank']} vec={row['vector_rank']} "
            f"rr={row['rerank_rank']} sent={row['sent']}",
            flush=True,
        )
    (folder / "results.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    (folder / "summary.md").write_text(summary(rows, name, with_answers, today), encoding="utf-8")
    return folder


def summary(rows: list[dict], name: str, with_answers: bool, today: dt.date) -> str:
    total = len(rows)
    passed = sum(r["passed"] for r in rows)
    lines = [
        f"# Eval run {name}",
        "",
        f"Date used for 'today': {today.isoformat()}. Answers: {'yes, ' + config.ANSWER_MODEL if with_answers else 'no (retrieval only)'}.",
        f"Retrieval settings: {config.CANDIDATES} candidates per search, {config.PASSAGES_TO_MODEL} passages to the model.",
        "",
        f"**Passed {passed} of {total}.**",
        "",
    ]
    counts: dict[str, int] = {}
    for r in rows:
        if r["first_failure"]:
            counts[r["first_failure"]] = counts.get(r["first_failure"], 0) + 1
    if counts:
        lines.append(
            "First stage where the evidence was lost: "
            + ", ".join(f"{k} {v}" for k, v in counts.items())
            + "."
        )
        lines.append("")
    lines += [
        "| id | kind | keyword | vector | fused | rerank | sent | cited | result |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        cited = "" if "cited_evidence" not in r else ("yes" if r["cited_evidence"] else "no")
        lines.append(
            f"| {r['id']} | {r['kind']} | {r['keyword_rank'] or '-'} | {r['vector_rank'] or '-'} | "
            f"{r['fused_rank'] or '-'} | {r['rerank_rank'] or '-'} | {'yes' if r['sent'] else 'no'} | {cited} | "
            f"{'pass' if r['passed'] else 'lost at ' + r['first_failure']} |"
        )
    return "\n".join(lines) + "\n"
