"""Save everything about one question: each search stage, what the model saw, and what it said."""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import asdict
from pathlib import Path

from . import config
from .answer import Answer, build_content
from .search import SearchResult


def trace_dict(result: SearchResult, ans: Answer | None, today: dt.date) -> dict:
    return {
        "question": result.query,
        "as_of": result.as_of.isoformat() if result.as_of else None,
        "timings_ms": {k: round(v, 1) for k, v in result.timings_ms.items()},
        "candidates": [c.to_json() for c in result.candidates],
        "sent_to_model": [c.passage_id for c in result.selected],
        "model_input": build_content(result, today),
        "answer": None
        if ans is None
        else {
            "text": ans.text,
            "segments": ans.segments,
            "citations": [asdict(c) for c in ans.citations],
            "stop_reason": ans.stop_reason,
            "model": ans.model,
            "usage": ans.usage,
            "request_id": ans.request_id,
            "latency_ms": round(ans.latency_ms, 1),
        },
    }


def save_trace(
    result: SearchResult, ans: Answer | None, today: dt.date | None = None, folder: Path | None = None
) -> Path:
    today = today or dt.date.today()
    folder = folder or config.TRACES_DIR
    folder.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", result.query.lower()).strip("-")[:48]
    path = folder / f"{dt.datetime.now():%Y%m%d-%H%M%S}-{slug}.json"
    path.write_text(
        json.dumps(trace_dict(result, ans, today), indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return path
