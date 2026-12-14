# Eval run answers-2

Date used for 'today': 2026-12-14. Answers: claude-haiku-5-5.
Retrieval settings: 30 candidates per search, 8 passages to the model.

**Passed 22 of 24.**

First stage where the evidence was lost: answer 2.

| id | kind | keyword | vector | fused | rerank | sent | cited | result |
|---|---|---|---|---|---|---|---|---|
| weekly-rest | simple | 1 | 2 | 1 | 8 | yes | yes | pass |
| weekly-rest-60 | simple | 3 | 1 | 1 | 1 | yes | yes | pass |
| night-duty-definition | simple | 22 | 4 | 9 | 2 | yes | yes | pass |
| night-landings | table | 1 | 3 | 1 | 1 | yes | yes | pass |
| fdp-six-landings | table | 1 | 1 | 1 | 1 | yes | yes | pass |
| augmented-isolated-seat | table | 2 | 2 | 1 | 1 | yes | yes | lost at answer |
| cumulative-7-days | table | 1 | 1 | 1 | 2 | yes | yes | pass |
| consecutive-nights | simple | 8 | 2 | 4 | 4 | yes | yes | pass |
| rest-before-flight | simple | 2 | 1 | 1 | 1 | yes | yes | pass |
| split-duty-4h | table | 6 | 1 | 3 | 2 | yes | yes | pass |
| return-time-zones | table | 2 | 1 | 2 | 1 | yes | yes | pass |
| records-kept | simple | 1 | 1 | 1 | 1 | yes | yes | pass |
| unforeseen-extension | simple | 4 | 1 | 1 | 1 | yes | yes | pass |
| deadline-jan-2024 | version | 9 | 5 | 5 | 3 | yes | yes | pass |
| deadline-after-rev2 | version | 10 | 7 | 5 | 4 | yes | yes | pass |
| cabin-crew-out-of-scope | negative | - | - | - | - | no | no | pass |
| implemented-june-2024 | version | 1 | 1 | 1 | 1 | yes | yes | pass |
| implemented-in-phases | event | 5 | 14 | 10 | 5 | yes | yes | pass |
| abeyance-today | event | 1 | 1 | 1 | 2 | yes | yes | pass |
| indigo-exempt-today | event | 1 | 2 | 1 | 1 | yes | yes | pass |
| indigo-paras-not-followed | event | 8 | 4 | 7 | 1 | yes | yes | pass |
| indigo-penalty | event | 2 | 6 | 3 | 2 | yes | yes | pass |
| night-rules-dec-2025 | version | 6 | 6 | 5 | 3 | yes | yes | lost at answer |
| rules-2019-not-in-library | negative | - | - | - | - | no | no | pass |
