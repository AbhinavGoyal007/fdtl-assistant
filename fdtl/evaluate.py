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
from .answer import Answer, answer, answer_from_reply, prompt_text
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


class StalePrompt(RuntimeError):
    """A saved answer was written for different passages than the search returns now."""


def load_saved_answer(folder: Path, question_id: str, result: SearchResult, today: dt.date) -> Answer | None:
    """The answer saved in `<run>/answers/<id>.json`, if it was written for exactly this prompt."""
    reply_file = folder / "answers" / f"{question_id}.json"
    if not reply_file.exists():
        return None
    prompt_file = folder / "prompts" / f"{question_id}.txt"
    if not prompt_file.exists() or prompt_file.read_text(encoding="utf-8") != prompt_text(result, today):
        raise StalePrompt(f"{question_id}: the passages or prompt changed since this answer was written")
    reply = json.loads(reply_file.read_text(encoding="utf-8"))
    return answer_from_reply(result, reply, reply.get("model", "unknown"))


def run(
    name: str,
    with_answers: bool,
    today: dt.date,
    only: set[str] | None = None,
    saved_answers: bool = False,
) -> Path:
    """Run the questions. `with_answers` calls the API; `saved_answers` reads replies saved in the run folder.

    Every run writes each question's full prompt to `<run>/prompts/<id>.txt`, so the answer step can be
    done (or redone) by any Claude session and its JSON reply saved to `<run>/answers/<id>.json`.
    """
    questions = [q for q in load_questions() if not only or q.id in only]
    folder = RUNS_DIR / name
    for sub_folder in ("traces", "prompts", "answers"):
        (folder / sub_folder).mkdir(parents=True, exist_ok=True)
    meta_file = folder / "run.json"
    if saved_answers and meta_file.exists():
        today = dt.date.fromisoformat(json.loads(meta_file.read_text())["today"])
    meta_file.write_text(json.dumps({"today": today.isoformat()}, indent=2))
    rows = []
    models: set[str] = set()
    for question in questions:
        result = search(question.question, question.as_of_date(today))
        if with_answers:
            ans = answer(result, today)
        elif saved_answers:
            ans = load_saved_answer(folder, question.id, result, today)
        else:
            ans = None
        if ans is not None:
            models.add(ans.model)
        (folder / "prompts" / f"{question.id}.txt").write_text(prompt_text(result, today), encoding="utf-8")
        with db.connect() as conn:
            evidence = evidence_passages(conn, question)
        row = score_question(question, result, ans, evidence)
        rows.append(row)
        (folder / "traces" / f"{question.id}.json").write_text(
            json.dumps(trace_dict(result, ans, today), indent=2, ensure_ascii=False), encoding="utf-8"
        )
        mark = "ok " if row["passed"] else (row["first_failure"] or "?")[:10].ljust(10)
        if ans is not None:
            row["model"] = ans.model
            row["bad_cites"] = ans.usage.get("bad_cites", 0)
        print(
            f"{mark:<10} {question.id:<28} kw={row['keyword_rank']} vec={row['vector_rank']} "
            f"rr={row['rerank_rank']} sent={row['sent']}",
            flush=True,
        )
    (folder / "results.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    answered_by = ", ".join(sorted(models)) if models else None
    (folder / "summary.md").write_text(summary(rows, name, answered_by, today), encoding="utf-8")
    return folder


def summary(rows: list[dict], name: str, answered_by: str | None, today: dt.date) -> str:
    total = len(rows)
    passed = sum(r["passed"] for r in rows)
    lines = [
        f"# Eval run {name}",
        "",
        f"Date used for 'today': {today.isoformat()}. Answers: {answered_by or 'no (retrieval only)'}.",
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


def find_saved_answer(question: str, as_of: dt.date | None) -> tuple[Answer, str] | None:
    """For the web app without an API key: a saved eval answer to this exact question and date.

    Looks through the eval runs, newest first, and returns the first answer whose saved prompt
    matches what the search returns now (so it is never shown for different passages).
    """
    by_text = {q.question.strip().lower(): q for q in load_questions()}
    q = by_text.get(question.strip().lower())
    if q is None:
        return None
    runs = sorted(
        (p.parent for p in RUNS_DIR.glob("*/run.json")), key=lambda p: p.stat().st_mtime, reverse=True
    )
    for folder in runs:
        if not (folder / "answers" / f"{q.id}.json").exists():
            continue
        run_today = dt.date.fromisoformat(json.loads((folder / "run.json").read_text())["today"])
        if q.as_of == "today":
            # "Today" in the run was its own date; the replay shows the answer as of that date.
            if as_of not in (dt.date.today(), run_today):
                continue
        elif q.as_of_date(run_today) != as_of:
            continue
        today = run_today
        result = search(q.question, q.as_of_date(run_today))
        try:
            ans = load_saved_answer(folder, q.id, result, today)
        except StalePrompt:
            continue
        if ans is not None:
            return ans, folder.name
    return None
