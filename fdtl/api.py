"""HTTP API for the web page: ask, search, list documents, open a source file at a page."""

from __future__ import annotations

import datetime as dt
from dataclasses import asdict
from pathlib import Path

import anthropic
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config, db
from .answer import MissingCredentials, answer, has_api_credentials
from .evaluate import find_saved_answer
from .search import search
from .trace import save_trace

app = FastAPI(title="FDTL research assistant")


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    as_of: str | None = Field(
        default=None, description="YYYY-MM-DD, or 'all' for every version; empty means today"
    )
    answer: bool = True


def _parse_as_of(value: str | None, today: dt.date) -> dt.date | None:
    if not value or value == "today":
        return today
    if value == "all":
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError as error:
        raise HTTPException(422, "The date must look like 2025-12-20, or be 'all'.") from error


@app.post("/api/ask")
def ask(request: AskRequest) -> dict:
    today = dt.date.today()
    result = search(request.question.strip(), _parse_as_of(request.as_of, today))
    ans = None
    error = None
    note = None
    if request.answer and not has_api_credentials():
        saved = find_saved_answer(result.query, result.as_of)
        if saved:
            ans, run_name = saved
            note = (
                f"No API key is set, so this is the saved answer from eval run '{run_name}' "
                f"({ans.model}), written for exactly the passages below."
            )
        else:
            error = (
                "No API key is set, and there is no saved answer for this question. Put ANTHROPIC_API_KEY=... "
                "in the .env file and restart to get answers to any question. The search results are shown below."
            )
    elif request.answer:
        try:
            ans = answer(result, today)
        except MissingCredentials as exc:
            error = f"{exc} The search results are shown below."
        except anthropic.AuthenticationError:
            error = "The answer step has no working Anthropic credentials. Set ANTHROPIC_API_KEY in the .env file."
        except anthropic.APIConnectionError:
            error = "Could not reach the Anthropic API. Check the internet connection and try again."
        except anthropic.RateLimitError:
            error = "The Anthropic API is rate limiting requests. Try again in a minute."
        except anthropic.APIStatusError as exc:
            error = f"The Anthropic API returned an error ({exc.status_code}). The search results are shown below."
    trace = save_trace(result, ans, today)
    return {
        "question": result.query,
        "as_of": result.as_of.isoformat() if result.as_of else None,
        "answer": None
        if ans is None
        else {
            "segments": ans.segments,
            "citations": [asdict(c) for c in ans.citations],
            "model": ans.model,
            "latency_ms": round(ans.latency_ms),
            "usage": ans.usage,
        },
        "error": error,
        "note": note,
        "sent": [c.passage_id for c in result.selected],
        "candidates": [c.to_json() for c in result.candidates[:40]],
        "timings_ms": {k: round(v) for k, v in result.timings_ms.items()},
        "trace": trace.name,
    }


@app.get("/api/documents")
def documents() -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute(
            """select d.id, d.library, d.title, d.short_title, d.issuer, d.version_label, d.issued_on,
                      d.in_force_from, d.in_force_to, d.superseded_by, d.url, d.pages, d.ocr_pages, d.notes,
                      count(p.id) as passages
               from documents d left join passages p on p.document_id = d.id
               group by d.id order by d.issued_on"""
        ).fetchall()
    return rows


@app.get("/api/files/{document_id}")
def source_file(document_id: str) -> FileResponse:
    with db.connect() as conn:
        row = conn.execute("select file_name from documents where id = %s", (document_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "No such document.")
    path = (config.FILES_DIR / row["file_name"]).resolve()
    if config.FILES_DIR.resolve() not in path.parents or not path.exists():
        raise HTTPException(404, "The source file is missing. Run `fdtl fetch`.")
    if path.suffix.lower() == ".pdf":
        return FileResponse(path, media_type="application/pdf", headers={"Content-Disposition": "inline"})
    # Saved web pages are someone else's HTML: show them with scripts and same-origin access disabled.
    return FileResponse(
        path,
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": "inline", "Content-Security-Policy": "sandbox"},
    )


_web = Path(config.ROOT / "web" / "dist")
if _web.exists():
    app.mount("/", StaticFiles(directory=_web, html=True), name="web")
