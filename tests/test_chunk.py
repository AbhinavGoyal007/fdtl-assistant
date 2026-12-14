from fdtl.answer import text_blocks
from fdtl.chunk import page_revisions, split_into_passages
from fdtl.extract import Page, html_to_text

HEADER = "CIVIL AVIATION REQUIREMENTS SECTION 7\nSERIES J PART III 24TH APRIL 2019"


def page(number: int, body: str, revision: str = "REV 1 Dated 8th JAN 2024") -> Page:
    return Page(number, f"{HEADER}\n{body}\n{number}\n{revision}", ocr=False)


PAGES = [
    page(1, "1. MINIMUM REST PERIODS\n1.1 Rest Period (Before the Flight) The minimum rest shall be:\na) 12 hours"),
    page(2, "1.6 Weekly Rest An operator shall ensure that the minimum weekly rest of continuous 48 hours\n"
            "including two local nights is provided."),
    page(3, "2. STANDBY\n2.1 General Operators shall include standby in the roster.", "REV 2 Dated 26 MAR 2024"),
    page(4, "3. POSITIONING\n3.1 All the time spent on positioning shall be counted as duty."),
]


def test_running_headers_page_numbers_and_revision_lines_are_removed():
    text = "\n".join(p.text for p in split_into_passages(PAGES))
    assert "SERIES J PART III" not in text
    assert "REV 1 Dated" not in text


def test_passages_keep_paragraph_number_page_and_revision():
    passages = split_into_passages(PAGES)
    weekly = next(p for p in passages if "weekly rest" in p.text)
    # 1, 1.1 and 1.6 are short, so they are merged into one passage that names the range.
    assert weekly.section == "1–1.6"
    assert (weekly.page_start, weekly.page_end) == (1, 2)
    assert weekly.page_revision == "Rev 1 dated 8th JAN 2024"
    standby = next(p for p in passages if "standby" in p.text)
    assert standby.page_revision == "Rev 2 dated 26 MAR 2024"


def test_a_sentence_split_across_lines_is_joined():
    weekly = next(p for p in split_into_passages(PAGES) if "weekly rest" in p.text)
    assert "continuous 48 hours including two local nights" in weekly.text


def test_a_date_line_does_not_open_a_paragraph():
    statement = [Page(1, "Findings and Enforcement Action\nPosted On:\n17 JAN 2026 8:46PM by PIB Delhi\nFollowing the delays, a committee was formed.", False)]
    [passage] = split_into_passages(statement)
    assert passage.section is None
    assert passage.text.startswith("Findings and Enforcement Action")


def test_numbers_inside_sentences_and_tables_do_not_start_a_paragraph():
    pages = [
        page(1, "6. LIMITS\n6.1 The maximum flight time is shown below.\n6.1.1 8 hrs 11.30 5\n"
                "12 hours of rest applies after it.\n6.2 The maximum duty period is one hour more."),
        page(2, "7. AUGMENTED CREW\n7.1 Text."),
        page(3, "8. LIMITS\n8.1 Text."),
        page(4, "9. SPLIT DUTY\n9.1 Text."),
    ]
    passages = split_into_passages(pages)
    first = next(p for p in passages if "maximum flight time" in p.text)
    assert "12 hours of rest" in first.text
    assert "6.1.1 8 hrs 11.30 5" in first.text


def test_table_rows_stay_on_their_own_lines():
    pages = [page(n, f"{n}. PART\n{n}.1 Text for part {n}.") for n in range(1, 4)]
    pages.append(page(4, "8. LIMITS\n8.1 Hours in a period are:\n8.1.1 In 7 consecutive days 35 60\n"
                         "8.1.2 In 14 consecutive days 65 100"))
    limits = next(p for p in split_into_passages(pages) if "consecutive days" in p.text)
    assert "35 60\n8.1.2 In 14 consecutive days 65 100" in limits.text


def test_page_revisions_are_read_from_each_page():
    assert page_revisions(PAGES)[3] == "Rev 2 dated 26 MAR 2024"


def test_html_statement_becomes_paragraph_text_without_scripts():
    source = "<html><script>var x=1;</script><body><h1>Title</h1><p>First &amp; second.</p><p>Next</p></body></html>"
    assert html_to_text(source) == "Title\n\nFirst & second.\n\nNext"


def test_text_blocks_split_at_sentences_and_list_items():
    blocks = text_blocks("The minimum rest shall be:\na) 12 hours\nb) 18 hours. Whichever is greater.", limit=40)
    assert blocks[0] == "The minimum rest shall be:"
    assert any(b.startswith("a) 12 hours") for b in blocks)
    assert all(len(b) <= 40 for b in blocks)
