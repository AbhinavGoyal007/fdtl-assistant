"""Write a cited answer from the retrieved passages with Claude.

Each passage goes to the model as a `search_result` block whose title carries the document,
version, date, status, paragraph and page. The passage text is split into short blocks so a
citation points at the sentences used, not the whole passage. Citations come back as
`search_result_location` objects, which map straight back to passage ids.
"""

from __future__ import annotations

import datetime as dt
import re
import time
from dataclasses import dataclass, field

import anthropic

from . import config
from .search import Candidate, SearchResult

SYSTEM = """You answer questions about India's flight duty time limitation (FDTL) rules for flight crew, using only the search results in the user's message. Each search result is a passage from a dated document. Its title names the document, version, issue date, status, paragraph and page.

- Answer from the search results only, and cite the passage for each fact you state.
- Rules change. When passages from different versions or from later orders disagree, go by what applied on the date the user gives, name that document, and mention the other text only when it matters to the question.
- If an order or letter withdrew, suspended or exempted a rule, say so and give its date.
- A statement issued after the date asked about can still report what applied on that date (for example, a later finding that a rule was not followed during a period). Use it for that period only.
- If the search results don't answer the question, say plainly that the documents found don't answer it and what is missing. Don't fill gaps from general knowledge.
- Start with a direct answer in one or two sentences, then any conditions. Stay under 150 words. Plain text, no headings or lists."""


class MissingCredentials(RuntimeError):
    """No Anthropic API key or sign-in is available, so only the search results can be shown."""


@dataclass
class Citation:
    number: int
    passage_id: str
    document_id: str
    short_title: str
    section: str | None
    page_start: int
    page_end: int
    cited_text: str
    file_name: str


@dataclass
class Answer:
    question: str
    as_of: dt.date | None
    segments: list[dict]  # [{"text": str, "citations": [number, ...]}]
    citations: list[Citation]
    stop_reason: str | None
    model: str
    usage: dict
    request_id: str | None
    latency_ms: float
    passages_sent: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        out = []
        for seg in self.segments:
            marks = "".join(f"[{n}]" for n in seg["citations"])
            out.append(seg["text"] + marks)
        return "".join(out).strip()


def status_label(c: Candidate, as_of: dt.date | None = None) -> str:
    if c.library in {"parliament", "government"}:
        if as_of and c.issued_on and c.issued_on > as_of:
            return "statement issued after the date asked about"
        return "statement"
    if c.in_force_to:
        replaced = f" by {c.superseded_by}" if c.superseded_by else ""
        return f"replaced on {c.in_force_to:%d %b %Y}{replaced}"
    return "no later replacement in this library"


def result_title(c: Candidate, as_of: dt.date | None = None) -> str:
    parts = [c.short_title]
    if c.version_label:
        parts.append(c.version_label)
    if c.issued_on:
        parts.append(f"issued {c.issued_on:%d %b %Y}")
    parts.append(status_label(c, as_of))
    if c.section:
        parts.append(f"para {c.section}")
    pages = f"p. {c.page_start}" if c.page_start == c.page_end else f"pp. {c.page_start}-{c.page_end}"
    parts.append(pages)
    if c.page_revision:
        parts.append(f"page last revised: {c.page_revision}")
    return " | ".join(parts)


def text_blocks(text: str, limit: int = 320) -> list[str]:
    """Split a passage at line and sentence ends into citable blocks of up to ~`limit` characters."""
    pieces = []
    for line in text.split("\n"):
        pieces.extend(s for s in re.split(r"(?<=[.;:])\s+(?=[A-Z(])", line) if s.strip())
    blocks: list[str] = []
    for piece in pieces:
        if (
            blocks
            and len(blocks[-1]) + len(piece) + 1 <= limit
            and not re.match(r"^\(?[a-z0-9ivx]{1,4}\)", piece)
        ):
            blocks[-1] += " " + piece
        else:
            blocks.append(piece)
    return blocks or [text]


def build_content(result: SearchResult, today: dt.date) -> list[dict]:
    content: list[dict] = []
    for c in result.selected:
        content.append(
            {
                "type": "search_result",
                "source": f"{c.passage_id}",
                "title": result_title(c, result.as_of),
                "content": [{"type": "text", "text": block} for block in text_blocks(c.text)],
                "citations": {"enabled": True},
            }
        )
    when = (
        f"Answer for the rules as they stood on {result.as_of:%d %B %Y}."
        if result.as_of
        else f"Today is {today:%d %B %Y}. Unless the question names another date, answer for the rules in force today."
    )
    content.append({"type": "text", "text": f"{when}\n\nQuestion: {result.query}"})
    return content


def answer(
    result: SearchResult, today: dt.date | None = None, client: anthropic.Anthropic | None = None
) -> Answer:
    today = today or dt.date.today()
    client = client or anthropic.Anthropic()
    started = time.perf_counter()
    request: dict = {
        "model": config.ANSWER_MODEL,
        "max_tokens": 16000,
        "system": SYSTEM,
        "output_config": {"effort": config.ANSWER_EFFORT},
        "messages": [{"role": "user", "content": build_content(result, today)}],
    }
    if not config.ANSWER_MODEL.startswith("claude-haiku"):
        # Larger models can hand a declined request to another model on the server.
        # Haiku has no such fallback (a list of fallback models is rejected), so a decline is shown as is.
        request |= {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    try:
        response = client.beta.messages.create(**request)
    except TypeError as error:
        # The SDK raises TypeError before sending when it finds no key, token or sign-in.
        if "authentication" in str(error):
            raise MissingCredentials(
                "No Anthropic credentials: put ANTHROPIC_API_KEY=... in the .env file, then restart."
            ) from error
        raise
    latency = (time.perf_counter() - started) * 1000

    segments: list[dict] = []
    citations: list[Citation] = []
    seen: dict[tuple[str, str], int] = {}
    if response.stop_reason != "refusal":
        for block in response.content:
            if block.type != "text":
                continue
            numbers = []
            for cite in block.citations or []:
                if cite.type != "search_result_location":
                    continue
                passage = result.selected[cite.search_result_index]
                key = (passage.passage_id, cite.cited_text)
                if key not in seen:
                    seen[key] = len(citations) + 1
                    citations.append(
                        Citation(
                            seen[key],
                            passage.passage_id,
                            passage.document_id,
                            passage.short_title,
                            passage.section,
                            passage.page_start,
                            passage.page_end,
                            cite.cited_text,
                            passage.file_name,
                        )
                    )
                numbers.append(seen[key])
            segments.append({"text": block.text, "citations": numbers})
    else:
        category = response.stop_details.category if response.stop_details else None
        segments.append({"text": f"[The model declined to answer: {category}]", "citations": []})

    return Answer(
        question=result.query,
        as_of=result.as_of,
        segments=segments,
        citations=citations,
        stop_reason=response.stop_reason,
        model=response.model,
        usage=response.usage.to_dict() if response.usage else {},
        request_id=getattr(response, "_request_id", None),
        latency_ms=latency,
        passages_sent=[c.passage_id for c in result.selected],
    )


# --- Answers without an API key -------------------------------------------------------------
#
# The same passages and rules can be given to Claude as plain text: each block of each passage gets
# an id such as "3.2" (result 3, block 2), and the reply is JSON that cites those ids. This is how the
# eval answers in eval/runs/ were produced without an API key (a Claude session answered each prompt
# file), and the web app replays those saved answers when no key is set. The ids map back to
# passages exactly as the API's `search_result_location` citations do.

REPLY_FORMAT = """Reply with JSON only, in this shape:
{"answer": [{"text": "one or two sentences of your answer", "cite": ["2.1", "2.3"]}, ...]}
Split your answer into pieces; for each piece list the ids of the blocks that support it ("2.3" means result 2, block 3). A piece with no support has an empty "cite" list."""


def prompt_text(result: SearchResult, today: dt.date) -> str:
    """The model input of `build_content`, written out as plain text with citable block ids."""
    parts = [f"SYSTEM\n{SYSTEM}\n\nUSER"]
    for i, c in enumerate(result.selected, start=1):
        blocks = "\n".join(f"[{i}.{j}] {b}" for j, b in enumerate(text_blocks(c.text), start=1))
        parts.append(
            f'<search_result index="{i}" title="{result_title(c, result.as_of)}">\n{blocks}\n</search_result>'
        )
    tail = build_content(result, today)[-1]["text"]
    parts.append(f"{tail}\n\n{REPLY_FORMAT}")
    return "\n\n".join(parts) + "\n"


def answer_from_reply(result: SearchResult, reply: dict, model: str, latency_ms: float = 0.0) -> Answer:
    """Turn a JSON reply written against `prompt_text` into an Answer with resolved citations.

    A cited id that names no block of the prompt is dropped and counted in `usage["bad_cites"]`.
    """
    blocks = [text_blocks(c.text) for c in result.selected]
    segments: list[dict] = []
    citations: list[Citation] = []
    seen: dict[tuple[str, str], int] = {}
    bad = 0
    pieces = reply.get("answer") or []
    for k, piece in enumerate(pieces):
        numbers = []
        for ref in piece.get("cite") or []:
            m = re.fullmatch(r"\s*(\d+)\.(\d+)\s*", str(ref))
            if (
                not m
                or not (1 <= int(m[1]) <= len(blocks))
                or not (1 <= int(m[2]) <= len(blocks[int(m[1]) - 1]))
            ):
                bad += 1
                continue
            passage = result.selected[int(m[1]) - 1]
            cited_text = blocks[int(m[1]) - 1][int(m[2]) - 1]
            key = (passage.passage_id, cited_text)
            if key not in seen:
                seen[key] = len(citations) + 1
                citations.append(
                    Citation(
                        seen[key],
                        passage.passage_id,
                        passage.document_id,
                        passage.short_title,
                        passage.section,
                        passage.page_start,
                        passage.page_end,
                        cited_text,
                        passage.file_name,
                    )
                )
            if seen[key] not in numbers:
                numbers.append(seen[key])
        text = str(piece.get("text", "")).strip()
        segments.append({"text": (" " if k else "") + text, "citations": numbers})
    return Answer(
        question=result.query,
        as_of=result.as_of,
        segments=segments,
        citations=citations,
        stop_reason="end_turn",
        model=model,
        usage={"bad_cites": bad},
        request_id=None,
        latency_ms=latency_ms,
        passages_sent=[c.passage_id for c in result.selected],
    )


def has_api_credentials() -> bool:
    import os

    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
