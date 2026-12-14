"""A JSON reply written against the plain-text prompt maps back to passages like API citations do."""

import datetime as dt

from fdtl.answer import answer_from_reply, prompt_text
from fdtl.search import Candidate, SearchResult


def _candidate(pid: str, text: str) -> Candidate:
    return Candidate(
        passage_id=pid, document_id="car-7j3-2024-rev2", short_title="DGCA CAR 7-J-III (Rev 2)", title="CAR",
        library="dgca-car", version_label="Issue III, Rev 2", issued_on=dt.date(2024, 3, 26),
        in_force_from=dt.date(2024, 3, 26), in_force_to=None, superseded_by=None, section="10.6",
        heading=None, page_start=11, page_end=11, page_revision=None, text=text, ocr=False,
        file_name="car-7j3-2024-rev2.pdf", url="",
    )


RESULT = SearchResult(
    query="How much weekly rest must a pilot get?",
    as_of=dt.date(2026, 12, 14),
    candidates=[],
    selected=[
        _candidate("rev2:40", "10.6 Weekly Rest. The weekly rest shall be 48 hours. It shall include two local nights."),
        _candidate("rev2:41", "10.6.1 The weekly rest shall be increased to 60 hours after more than 3 night duties."),
    ],
)


def test_prompt_numbers_every_block():
    prompt = prompt_text(RESULT, dt.date(2026, 12, 14))
    assert "[1.1] 10.6 Weekly Rest." in prompt
    assert "[2.1] 10.6.1" in prompt
    assert prompt.startswith("SYSTEM\n")


def test_reply_citations_resolve_to_passages_and_bad_ids_are_counted():
    reply = {
        "answer": [
            {"text": "48 hours, including two local nights.", "cite": ["1.1", "1.2", "1.1"]},
            {"text": "It rises to 60 hours after more than 3 night duties.", "cite": ["2.1", "7.1", "x"]},
        ]
    }
    ans = answer_from_reply(RESULT, reply, "test-model")
    # Short sentences are merged into one block, so passage 1 has only block 1.1 and "1.2" is not an id.
    assert [c.passage_id for c in ans.citations] == ["rev2:40", "rev2:41"]
    assert ans.segments[0]["citations"] == [1]
    assert ans.usage["bad_cites"] == 3  # 1.2, 7.1 and x
    assert ans.text.startswith("48 hours, including two local nights.[1] It rises")
