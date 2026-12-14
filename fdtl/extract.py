"""Turn a source file into pages of text.

PDF pages use their text layer. A page whose text layer is (nearly) empty is a scan, so it is
rendered to an image and read with OCR. HTML pages (government press statements) become a
single page of paragraph text.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path

import pymupdf

from . import config


@dataclass(frozen=True)
class Page:
    number: int  # 1-based, as printed by a PDF viewer
    text: str
    ocr: bool


def extract(path: Path, text_start: str | None = None, text_end: str | None = None) -> list[Page]:
    if path.suffix.lower() in {".html", ".htm"}:
        text = html_to_text(path.read_text(encoding="utf-8", errors="replace"))
        return [Page(1, article_body(text, text_start, text_end), False)]
    return pdf_pages(path)


def article_body(text: str, start: str | None, end: str | None) -> str:
    """Cut a web page down to its article: from the first `start` to the next `end` (both optional).

    The markers are part of the source list, so a page whose layout changed fails loudly
    instead of importing menus and sidebars.
    """
    if start:
        i = text.find(start)
        if i < 0:
            raise ValueError(f"start marker not found in page: {start!r}")
        text = text[i:]
    if end:
        j = text.find(end)
        if j < 0:
            raise ValueError(f"end marker not found in page: {end!r}")
        text = text[:j]
    return text.strip()


def pdf_pages(path: Path) -> list[Page]:
    pages = []
    with pymupdf.open(path) as doc:
        for index, page in enumerate(doc):
            text = page.get_text("text", sort=True)
            if len(text.strip()) >= config.OCR_MIN_CHARS:
                pages.append(Page(index + 1, _tidy(text), False))
            else:
                pages.append(Page(index + 1, _tidy(ocr_page(page)), True))
    return pages


@lru_cache(maxsize=1)
def _ocr_engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def ocr_page(page: pymupdf.Page, dpi: int = 220) -> str:
    """Read a scanned page. Lines are rebuilt from the OCR boxes, top to bottom, left to right."""
    image = page.get_pixmap(dpi=dpi).tobytes("png")
    result, _ = _ocr_engine()(image)
    if not result:
        return ""
    boxes = []
    for points, text, _score in result:
        ys = [p[1] for p in points]
        xs = [p[0] for p in points]
        boxes.append((min(ys), max(ys), min(xs), text))
    boxes.sort()
    lines: list[list[tuple[float, str]]] = []
    line_bottom = None
    for top, bottom, left, text in boxes:
        # A box that starts above the middle of the current line belongs to the same line.
        if lines and line_bottom is not None and top < line_bottom - (bottom - top) / 2:
            lines[-1].append((left, text))
            line_bottom = max(line_bottom, bottom)
        else:
            lines.append([(left, text)])
            line_bottom = bottom
    return "\n".join(" ".join(t for _, t in sorted(line)) for line in lines)


class _ParagraphText(HTMLParser):
    """Collects the text of headings, paragraphs and list items; ignores scripts and styles."""

    BLOCKS = {"p", "li", "h1", "h2", "h3", "h4", "td", "th", "div", "br", "tr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in {"script", "style", "noscript", "nav", "header", "footer"}:
            self.skip += 1
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "nav", "header", "footer"} and self.skip:
            self.skip -= 1
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.parts.append(data)


def html_to_text(source: str) -> str:
    parser = _ParagraphText()
    parser.feed(source)
    return _tidy(html.unescape("".join(parser.parts)))


def _tidy(text: str) -> str:
    text = text.replace(" ", " ").replace("​", "")
    text = re.sub(r"[ \t]+", " ", text)
    lines = [line.strip() for line in text.splitlines()]
    out: list[str] = []
    for line in lines:
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip()
