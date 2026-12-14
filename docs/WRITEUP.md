# FDTL research assistant: one good answer, one weak answer, and what I found

Abhinav Goyal · Polaris Aviation, Applied AI and Document Systems assignment · 14 December 2026

Code: https://github.com/AbhinavGoyal007/fdtl-assistant

## 1. What I built

A research assistant for India's pilot duty and rest rules: DGCA's CAR Section 7 Series J Part III, the "FDTL" rules. These rules changed twice in 2024 and were partly set aside for IndiGo between December 2025 and February 2026. The right answer therefore depends on the date, so every question is really "what applied on this date, and where does it say so?"

**Library:** 7 documents, 139 passages.

- **DGCA rulebook:** two versions, Rev 1 (8 Jan 2024) and Rev 2 (26 Mar 2024).
- **Parliament:** a Lok Sabha answer (25 Jul 2024).
- **Government:** three PIB releases (4 Dec 2025, 5 Dec 2025, 17 Jan 2026).
- **Broadcaster:** a News On AIR report (11 Feb 2026).

**Pipeline:**

- **Import:**
    - Text comes from PyMuPDF. Pages with no text layer go through OCR (RapidOCR).
    - Text is split on the rulebook's own paragraph numbers. Each passage keeps its document, version, paragraph, page and the revision printed on that page. The Rev 2 file still prints "Rev 1" on most of its pages.
    - An import is keyed by the file's hash and the pipeline version. Running it again changes nothing; changing the splitter re-imports.
- **Search:**
    - Postgres full-text search and pgvector (bge-base) run side by side.
    - The two lists are fused (reciprocal rank fusion), a cross-encoder reranks the top 30, and the top 8 go to the model.
    - An "as of" date decides which version of the rules can be searched.
- **Answer:**
    - Claude answers from the 8 passages only.
    - Each citation resolves to a passage and page, and the web page opens the source PDF at that page.
- **Evaluation:**
    - 24 labelled questions. Each label names its evidence by document plus a phrase from the source, not by passage id, so labels survive re-chunking.
    - For each question the report gives the first stage where the evidence was lost: extraction, retrieval, fusion, rerank, citation or answer.

Section 5 says how this was built and which parts were recreated.

## 2. A question it answered well

**Question:** "Is there still a fixed date by which airlines must move from the 2019 rules to the new rules?" Rules as of 15 April 2024. Run `answers-2`.

**Evidence sent to the model** (8 passages, including these):

- Rev 2, para 2.2, p. 2: "All operators engaged in scheduled air transport operations may continue to operate in compliance with CAR Section 7 Series J Part III Issue III dated 24th April 2019 till approval of their respective scheme in compliance with this CAR."
- Lok Sabha Q485, 25 Jul 2024. The question asks "whether … new pilot duty norms … have been implemented from 1.6.2024". The answer cites Revision 2 dated 26.03.2024 and the same transition clause.
- Not searchable: Rev 1's para 2.2, which reads "… or 01 June 2024 whichever is earlier". Rev 1 was replaced on 26 March 2024.

**Answer** (quoted):
> No fixed date appears in the documents found. For the rules as they stood on 15 April 2024, Rev 2 of CAR Section 7 Series J Part III (dated 26 March 2024) para 2.2 lets operators keep operating under the 2019 Issue III until their own scheme is approved under Rev 2.[1] The Lok Sabha answer of 25 July 2024, a statement issued after the date asked about, repeats the same transition clause and gives no deadline. The 1.6.2024 date appears only in the member's question, not in the answer.[2][3][4] Missing from the documents found: any date by which operators must get their scheme approved, or any date on which the 2019 rules end.

![Good answer](img/good-deadline-after-rev2.png)

**My judgment: correct.**

- Rev 2 removed the 1 June 2024 cut-off that Rev 1 had. The answer goes by the version in force on 15 April 2024 and cites para 2.2 on page 2.
- It also avoids the trap in the Lok Sabha document: "implemented from 1.6.2024" is the MP's question, not the ministry's answer.
- Asked as of 15 February 2024 (question `deadline-jan-2024`), the same question gets the opposite answer, 1 June 2024, from Rev 1. The date switch is doing its job.

## 3. A question it handled poorly

**Question:** "Did IndiGo have to follow the night duty limits on 20 December 2025?" Rules as of 20 December 2025. Run `answers-1`, before the fix.

**Evidence sent to the model:**

- PIB, 5 Dec 2025: "The Flight Duty Time Limitations (FDTL) orders of the DGCA have been placed in abeyance with immediate effect."
- Two passages from PIB, 4 Dec 2025.
- Rev 2 paras 4.8, 6–6.1, 7.2.3, 9 and 13.3.

**Not retrieved:**

- The passage that answers the question, from PIB, 17 Jan 2026: "In addition for continued non-compliance with the provisions of CAR 7/J/III (Revised FDTL CAR) Para 3.11 and Para 6.1.4) for a period of 68 days, i.e., from 05 December 2025 to 10 February 2026 (both days inclusive)."
- News On AIR, 11 Feb 2026, which says IndiGo's temporary FDTL exemptions "were valid only till yesterday".

**Answer** (quoted):
> The documents found do not establish whether IndiGo had to follow the night duty limits on 20 December 2025. On 5 December 2025 the Minister stated that the DGCA FDTL orders were placed in abeyance with immediate effect, which suggests those orders were suspended from that date.[1] The statement gives no end date for the abeyance and the results contain no later order or notice saying whether it was still in force, or lifted or extended, on 20 December 2025. The only night duty limit found is in DGCA CAR 7-J-III (Rev 2), which lists 8 hours for operations encroaching night duty, but that CAR's status on 20 December given the abeyance is not stated.[2][3]

**My judgment: not invented, but not useful, and partly wrong.**

- The library does hold the answer. A good answer would say no:
    - IndiGo was under a one-time DGCA exemption from certain FDTL provisions until 10 February 2026 (News On AIR).
    - DGCA's January 2026 findings name the provisions as para 3.11 (the night-duty definition) and para 6.1.4 (duties that run into the night), for 5 December 2025 to 10 February 2026.
- "8 hours" is the flight-time column of the 6.1.4 row. The limits that bind at night are an FDP of 10:00 and 2 landings.

## 4. Investigating the weak answer

### Where it first went wrong

It went wrong at retrieval, before the model was involved. I got there in three steps:

1. The eval row showed keyword rank "–" and vector rank "–": neither search returned the evidence passage at all.
2. `fdtl find "from 05 December 2025 to 10 February 2026"` returned passage `pib-2215709-2026-01-17:3`. So extraction and chunking had kept the text.
3. That release was issued on 17 January 2026, but the question is as of 20 December 2025, and my date filter only searched documents dated on or before the "as of" date.

I designed that filter for rule versions, so that Rev 1's June 2024 deadline cannot leak into an April 2024 answer, and then applied it to every document. That is wrong for statements: a later document can be the only record of what applied earlier.

### First experiment, and what would change my mind

**Experiment:** run the same search with no date filter (`--as-of all`) and see where the evidence lands. I expected it to reach the top 8.

**What would change my mind:** if it still didn't reach the top 8, the filter was not the only cause. That is what happened:

- The 17 January release came first, but only by its opening passage.
- The evidence passage itself was in neither search's top 30.

The reason: it is a chunk cut from the middle of a penalty table. It starts "CAR 3/C/II – Annexure III, Para 2.4 / Post holders failed …". The PIB page has no numbered headings, so the splitter gave the chunk no heading. Its text never says IndiGo, FDTL penalty or night; it only refers to "Para 3.11 and Para 6.1.4". Neither search had anything to match.

### The fix I tried (commit `eddf0f6`)

1. **Date filter:** the filter now applies only to versions of the rules. Statements can always be searched, and their title in the prompt says "statement issued after the date asked about". I added one prompt rule: a later statement can report what applied on the date.
2. **Chunk headings:** a passage with no heading of its own is indexed under its document's title. The table chunk is now indexed under "Indigo Flight Disruptions – December 2025: Findings, Enforcement Action and Systemic Reforms".

### What changed (same 24 questions, run `answers-2`)

| | before (`answers-1`) | after (`answers-2`) |
|---|---|---|
| This question's evidence | not retrieved | keyword 6, vector 6, fused 5, rerank 3: sent and cited |
| `indigo-penalty` (same table chunk) | rerank 11, not sent; the model added five ₹30 lakh rows and said ₹1.5 crore | rerank 2; answer "₹22.20 crore", correct |
| Questions passing, same checks | 21 of 24 | 23 of 24 |

**The cost:** the two questions dated 2024 can now see the 2025–26 statements. Their evidence dropped from fused rank 1–2 to 5. It is still sent and the answers are still right, but this is the trade-off to watch as the library grows.

### What still fails

**1. This answer is still weak.** After the fix it reads:

> The documents found do not answer this. None of them mention night duty limits, so they cannot confirm whether those limits applied to IndiGo on 20 December 2025. … A later PIB finding (17 January 2026) says IndiGo was in continued non-compliance with CAR 7/J/III paras 3.11 and 6.1.4 from 5 December 2025 to 10 February 2026. That conflicts with the abeyance and does not say which limits, night duty included, were covered.

![Weak answer after the fix](img/weak-night-duty-after-fix.png)

- The model now cites the right passage, but it doesn't know that 3.11 and 6.1.4 are the night-duty paragraphs: neither paragraph's text was among its 8 passages.
- My answer check passed this answer only because it contained the word "abeyance". After reading the answer I tightened the label. A right answer can't say the documents don't answer it. With that change the run scores 22 of 24, and this question fails at "answer".
- **Next experiment: cross-reference expansion.** When a passage sent to the model cites "Para N" of CAR 7/J/III, add that paragraph, from the version in force on the date, to the prompt.
- **What would change my mind:** if, with 3.11 and 6.1.4 in front of it, the model still says the documents don't answer the question, then the problem is the model's reasoning, not retrieval. I would then run the same saved prompt on Sonnet and Opus to separate the model from the prompt.
- **A limit no fix will remove:** DGCA's own exemption letter to IndiGo is not in the library. I couldn't find it published as a file. The best answer here is built from a minister's statement, a broadcaster's report and a penalty order.

**2. A table header lost in extraction.**

- For "maximum FDP for a three-pilot crew with an isolated rest seat", both runs answered 14 hours. The PDF table says 15; 14 is the basic rest seat.
- PyMuPDF flattened the header of the 7.1 table into "Maximum Flight Duty Period Maximum Max No. of Sub Para Flight Isolated Basic Landings Time Bunk Rest Rest Seat Seat", and the model matched the columns wrongly.
- The eval labels this an answer failure, but the real first failure is extraction. My evidence check matches a phrase from the row, which survived, so it can't see that the header was lost. That is a limit of my eval.
- **Next:** extract table pages with PyMuPDF's `find_tables()` and write each row with its column names.

## 5. How this was built, and what was recreated

**Built this week:** I built this project this week, for this application, using Claude Code as a coding assistant (the brief welcomes AI tools). I chose:

- the domain and the documents;
- a date-aware library rather than one flat index;
- labels written as document plus phrase, with a first-failure-stage report;
- the diagnosis and fix above.

**Recreated: the answer step for the two eval runs.** No Anthropic API key was used.

- The pipeline wrote each question's full model input to `eval/runs/<run>/prompts/<id>.txt`: the rules, the 8 passages with numbered blocks, and the date line.
- Claude Haiku 5.5 answered each file in a separate Claude Code session and returned JSON citing block ids.
- The pipeline mapped those ids back to passages and pages and scored the answers.

**The API path:**

- With `ANTHROPIC_API_KEY` set, `fdtl eval --answers` and the web page call the Claude API directly, with the same passages and rules and with the API's own search-result citations. I have not run that path with a key.
- Without a key, the web page replays the saved answer for the 24 labelled questions, and only when the passages match exactly. For any other question it shows the search results.

**Sources:**

- The Rev 2 PDF is the copy published by Bar & Bench; I couldn't find it on DGCA's site.
- The 2019 issue and DGCA's December 2025 letters were not available as files, so the library uses the government statements that describe them.
