# Eval run answers-1

Date used for 'today': 2026-12-14. Answers: claude-haiku-5-5.
Retrieval settings: 30 candidates per search, 8 passages to the model.

**Passed 21 of 24.**

First stage where the evidence was lost: answer 1, rerank 1, retrieval 1.

| id | kind | keyword | vector | fused | rerank | sent | cited | result |
|---|---|---|---|---|---|---|---|---|
| weekly-rest | simple | 1 | 2 | 1 | 8 | yes | yes | pass |
| weekly-rest-60 | simple | 3 | 1 | 1 | 1 | yes | yes | pass |
| night-duty-definition | simple | 20 | 4 | 9 | 2 | yes | yes | pass |
| night-landings | table | 1 | 3 | 1 | 1 | yes | yes | pass |
| fdp-six-landings | table | 1 | 1 | 1 | 1 | yes | yes | pass |
| augmented-isolated-seat | table | 1 | 2 | 1 | 1 | yes | yes | lost at answer |
| cumulative-7-days | table | 1 | 1 | 1 | 2 | yes | yes | pass |
| consecutive-nights | simple | 6 | 2 | 4 | 4 | yes | yes | pass |
| rest-before-flight | simple | 1 | 1 | 1 | 1 | yes | yes | pass |
| split-duty-4h | table | 5 | 1 | 3 | 2 | yes | yes | pass |
| return-time-zones | table | 2 | 1 | 2 | 1 | yes | yes | pass |
| records-kept | simple | 1 | 1 | 1 | 1 | yes | yes | pass |
| unforeseen-extension | simple | 3 | 1 | 1 | 1 | yes | yes | pass |
| deadline-jan-2024 | version | 4 | 1 | 1 | 3 | yes | yes | pass |
| deadline-after-rev2 | version | 4 | 2 | 2 | 4 | yes | yes | pass |
| cabin-crew-out-of-scope | negative | - | - | - | - | no | no | pass |
| implemented-june-2024 | version | 1 | 1 | 1 | 1 | yes | yes | pass |
| implemented-in-phases | event | 5 | 22 | 14 | 2 | yes | yes | pass |
| abeyance-today | event | 1 | 1 | 1 | 2 | yes | yes | pass |
| indigo-exempt-today | event | 4 | 1 | 1 | 1 | yes | yes | pass |
| indigo-paras-not-followed | event | 15 | 5 | 7 | 6 | yes | yes | pass |
| indigo-penalty | event | 4 | 8 | 7 | 11 | no | no | lost at rerank |
| night-rules-dec-2025 | version | - | - | - | - | no | no | lost at retrieval |
| rules-2019-not-in-library | negative | - | - | - | - | no | no | pass |
