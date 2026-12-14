"""Split a document's pages into passages that follow its numbered paragraphs.

DGCA documents number their paragraphs (3.11, 6.1.2 ...). A passage starts at a numbered
paragraph, keeps that number as its `section`, and remembers the pages it spans, so an
answer can cite "para 6.1.2, page 12". Very short neighbouring paragraphs are merged and very
long ones are split, without crossing into a different top-level section.
Text without numbering (letters, statements) is cut into windows at paragraph breaks.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .extract import Page

MIN_CHARS = 350
MAX_CHARS = 1600

# "6.1.2 Text", "6.1.2. Text", "3.11 (a) ...". The first number is capped to skip times like "13 hours".
SECTION_RE = re.compile(
    r"^(?P<num>(?:[1-9]|1[0-9]|2[0-5])(?:\.\d{1,2}){0,3})\.?\s+(?P<rest>[A-Z(\"'“‘a-z].*)$"
)
TOP_HEADING_RE = re.compile(r"^(?P<num>(?:[1-9]|1[0-9]|2[0-5]))\.?\s+(?P<rest>[A-Z][A-Z0-9 ,:&/'’()\-]{3,})$")
# Amended DGCA documents print, on each page, the revision that page last changed in: "REV 1 Dated 8th JAN 2024".
PAGE_REVISION_RE = re.compile(r"^REV\.?\s*(?P<rev>\d+)\s*,?\s*(?:dated|dt\.?)\s*(?P<date>.+)$", re.I)


@dataclass
class Passage:
    seq: int
    section: str | None
    heading: str | None
    page_start: int
    page_end: int
    text: str
    ocr: bool
    page_revision: str | None = None


@dataclass
class _Draft:
    section: str | None
    heading: str | None
    lines: list[tuple[int, str]] = field(default_factory=list)
    ocr: bool = False
    last_section: str | None = None

    @property
    def chars(self) -> int:
        return sum(len(text) + 1 for _, text in self.lines)


def repeated_lines(pages: list[Page]) -> set[str]:
    """Lines printed on most pages (running headers and footers), compared without digits."""
    if len(pages) < 4:
        return set()
    counts: Counter[str] = Counter()
    for page in pages:
        counts.update({_norm(line) for line in page.text.splitlines() if line.strip()})
    return {line for line, n in counts.items() if n >= max(3, len(pages) // 2) and len(line) < 140}


def _norm(line: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", line.strip().lower()))


def _is_page_number(line: str) -> bool:
    return bool(re.fullmatch(r"(page\s*)?\d{1,3}(\s*(of|/)\s*\d{1,3})?", line.strip(), re.I))


def _numbered(section: str | None) -> tuple[int, ...]:
    return tuple(int(p) for p in section.split(".")) if section else ()


def page_revisions(pages: list[Page]) -> dict[int, str]:
    """The revision printed on each page, such as {3: "Rev 1 dated 8th Jan 2024"}."""
    found: dict[int, str] = {}
    for page in pages:
        for line in page.text.splitlines():
            match = PAGE_REVISION_RE.match(line.strip())
            if match:
                found[page.number] = f"Rev {match['rev']} dated {match['date'].strip()}"
    return found


def split_into_passages(pages: list[Page]) -> list[Passage]:
    noise = repeated_lines(pages)
    revisions = page_revisions(pages)
    lines: list[tuple[int, str, bool]] = []
    for page in pages:
        for line in page.text.splitlines():
            if (
                line.strip()
                and _norm(line) not in noise
                and not _is_page_number(line)
                and not PAGE_REVISION_RE.match(line.strip())
            ):
                lines.append((page.number, line.strip(), page.ocr))

    drafts: list[_Draft] = []
    current = _Draft(section=None, heading=None)
    top_heading: str | None = None
    last_section: tuple[int, ...] = ()

    for page_no, line, ocr in lines:
        top = TOP_HEADING_RE.match(line)
        match = SECTION_RE.match(line)
        if match and _plausible_next(last_section, _numbered(match["num"])):
            number = match["num"]
            if top:
                top_heading = f"{top['num']}. {top['rest'].strip().title()}"
            if current.lines:
                drafts.append(current)
            current = _Draft(section=number, heading=top_heading, last_section=number)
            last_section = _numbered(number)
        current.lines.append((page_no, line))
        current.ocr = current.ocr or ocr
    if current.lines:
        drafts.append(current)

    merged = _merge_small(drafts)
    passages: list[Passage] = []
    for draft in merged:
        for piece in _split_long(draft):
            text = _join(piece.lines)
            if len(text) < 40 and passages:
                continue
            section = piece.section
            if section and piece.last_section and piece.last_section != section:
                section = f"{section}–{piece.last_section}"
            pages_used = range(piece.lines[0][0], piece.lines[-1][0] + 1)
            page_revision = (
                "; ".join(dict.fromkeys(revisions[n] for n in pages_used if n in revisions)) or None
            )
            passages.append(
                Passage(
                    seq=len(passages),
                    section=section,
                    heading=piece.heading,
                    page_start=piece.lines[0][0],
                    page_end=piece.lines[-1][0],
                    text=text,
                    ocr=piece.ocr,
                    page_revision=page_revision,
                )
            )
    return passages


def _plausible_next(previous: tuple[int, ...], candidate: tuple[int, ...]) -> bool:
    """Accept a paragraph number only if it can follow the previous one in the document.

    This keeps numbers inside tables and sentences ("2 hours", "10 landings") from opening a
    paragraph. Going back is allowed only to a new top-level section that is not far behind
    (annexures restart their numbering).
    """
    if not previous:
        # The first numbered paragraph of a document is 1, 2 or 3; a date such as "17 JAN 2026" is not.
        return candidate[0] <= 3
    if candidate[0] == previous[0]:
        return candidate > previous
    if candidate[0] == previous[0] + 1:
        return all(part <= 2 for part in candidate[1:])
    return len(candidate) == 1 and candidate[0] == 1


def _merge_small(drafts: list[_Draft]) -> list[_Draft]:
    out: list[_Draft] = []
    for draft in drafts:
        if (
            out
            and out[-1].chars < MIN_CHARS
            and out[-1].chars + draft.chars <= MAX_CHARS
            and _same_top(out[-1].section, draft.section)
        ):
            out[-1].lines.extend(draft.lines)
            out[-1].ocr = out[-1].ocr or draft.ocr
            out[-1].last_section = draft.last_section or out[-1].last_section
        else:
            out.append(draft)
    return out


def _same_top(a: str | None, b: str | None) -> bool:
    return (a or "").split(".")[0] == (b or "").split(".")[0]


def _split_long(draft: _Draft) -> list[_Draft]:
    if draft.chars <= MAX_CHARS:
        return [draft]
    pieces: list[_Draft] = []
    piece = _Draft(draft.section, draft.heading, ocr=draft.ocr, last_section=draft.last_section)
    for page_no, line in draft.lines:
        if piece.chars + len(line) > MAX_CHARS and piece.chars >= MIN_CHARS:
            pieces.append(piece)
            piece = _Draft(draft.section, draft.heading, ocr=draft.ocr, last_section=draft.last_section)
        piece.lines.append((page_no, line))
    if piece.lines:
        pieces.append(piece)
    return pieces


def _join(lines: list[tuple[int, str]]) -> str:
    """Join lines, keeping a line break where a sentence, list item or table row seems to end."""
    out = ""
    previous = ""
    for _, line in lines:
        if not out:
            out = line
        elif (
            re.search(r"[.:;]$", out)
            or re.match(r"^(\(?[a-z0-9ivx]{1,4}\)|[•\-–]|Note)", line)
            or _looks_like_table_row(line)
            or _looks_like_table_row(previous)
        ):
            out += "\n" + line
        else:
            out += " " + line
        previous = line
    return out


def _looks_like_table_row(line: str) -> bool:
    """Table rows in these documents are short lines with several numbers or times (\"6.1.1 8 hrs 11.30 5\")."""
    return len(re.findall(r"\b\d+(?:[.:]\d+)?\b", line)) >= 2 and len(line) < 90
