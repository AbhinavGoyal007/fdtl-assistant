"""Import source files into Postgres: extract, split, embed, then write in one transaction.

Imports are safe to repeat. A document whose file hash is already stored is skipped. A changed
file replaces the old passages inside a single transaction, so a crash half-way leaves the
previous import intact. Every attempt is logged in import_runs.
"""

from __future__ import annotations

import traceback
from dataclasses import dataclass

from . import config, db
from .chunk import split_into_passages
from .extract import extract
from .models import embed_passages
from .sources import Source, sha256_of

# Bump when extraction, splitting or the embedding model changes: documents imported by an older
# pipeline are then imported again even though their files did not change.
PIPELINE = f"split-4+{config.EMBED_MODEL}"


@dataclass
class ImportResult:
    document_id: str
    status: str
    passages: int = 0
    ocr_pages: int = 0
    pages: int = 0
    error: str | None = None


def passage_embedding_text(heading: str | None, text: str) -> str:
    return f"{heading}\n{text}" if heading else text


def import_source(source: Source, force: bool = False) -> ImportResult:
    sha = sha256_of(source.path)
    if sha != source.sha256:
        raise ValueError(f"{source.id}: file hash does not match sources.yaml; run `fdtl fetch` first")

    with db.connect() as conn:
        stored = conn.execute("select sha256, pipeline from documents where id = %s", (source.id,)).fetchone()
        if stored and stored["sha256"] == sha and stored["pipeline"] == PIPELINE and not force:
            conn.execute(
                "insert into import_runs (document_id, sha256, status, finished_at) "
                "values (%s, %s, 'skipped', now())",
                (source.id, sha),
            )
            return ImportResult(source.id, "skipped")

    try:
        pages = extract(source.path, source.text_start, source.text_end)
        passages = split_into_passages(pages)
        if not passages:
            raise ValueError("no text found in the file, even after OCR")
        # A passage with no heading of its own (web pages, Parliament answers) is indexed under the
        # document title, so a chunk cut from the middle of a table still says what it is about.
        for p in passages:
            if not p.heading:
                p.heading = source.title
        vectors = embed_passages([passage_embedding_text(p.heading, p.text) for p in passages])
        ocr_pages = sum(1 for p in pages if p.ocr)

        with db.connect() as conn, conn.transaction():
            conn.execute("delete from documents where id = %s", (source.id,))
            conn.execute(
                """insert into documents (id, library, title, short_title, issuer, version_label, issued_on,
                       in_force_from, in_force_to, superseded_by, url, file_name, sha256, pipeline, pages, ocr_pages, notes)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    source.id,
                    source.library,
                    source.title,
                    source.short_title,
                    source.issuer,
                    source.version_label,
                    source.issued_on,
                    source.in_force_from,
                    source.in_force_to,
                    source.superseded_by,
                    source.url,
                    source.file,
                    sha,
                    PIPELINE,
                    len(pages),
                    ocr_pages,
                    source.notes,
                ),
            )
            with conn.cursor() as cur:
                cur.executemany(
                    """insert into passages (id, document_id, seq, section, heading, page_start, page_end,
                           page_revision, text, ocr, embedding)
                       values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    [
                        (
                            f"{source.id}:{p.seq}",
                            source.id,
                            p.seq,
                            p.section,
                            p.heading,
                            p.page_start,
                            p.page_end,
                            p.page_revision,
                            p.text,
                            p.ocr,
                            vector,
                        )
                        for p, vector in zip(passages, vectors, strict=True)
                    ],
                )
            conn.execute(
                "insert into import_runs (document_id, sha256, status, passages, ocr_pages, finished_at) "
                "values (%s, %s, 'imported', %s, %s, now())",
                (source.id, sha, len(passages), ocr_pages),
            )
        return ImportResult(source.id, "imported", len(passages), ocr_pages, len(pages))
    except Exception as error:  # noqa: BLE001 - recorded, then raised again
        with db.connect() as conn:
            conn.execute(
                "insert into import_runs (document_id, sha256, status, error, finished_at) "
                "values (%s, %s, 'failed', %s, now())",
                (source.id, sha, "".join(traceback.format_exception_only(error)).strip()),
            )
        raise
