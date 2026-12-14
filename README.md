# FDTL research assistant

Ask questions about India's pilot duty and rest rules (DGCA CAR Section 7 Series J Part III, "FDTL") and get answers that cite the document, version, paragraph and page, for the rules as they stood on a date you pick.

The write-up for the Polaris assignment is in [docs/WRITEUP.md](docs/WRITEUP.md).

## Run it

You need Docker, [uv](https://docs.astral.sh/uv/) and Node with pnpm (pnpm only to rebuild the page).

```bash
docker compose up -d              # Postgres 16 + pgvector on 127.0.0.1:5442
uv sync
uv run fdtl ingest                # imports corpus/files; downloads the two local models (~0.4 GB) the first time
(cd web && pnpm install && pnpm build)
uv run fdtl serve                 # http://localhost:8710
```

**No API key needed to try it.** Search runs locally. Without a key, the six example questions on the page (and the other labelled questions) replay the answer saved in the latest eval run, but only when the search returns exactly the passages that answer was written for. Any other question shows its search results.

**With a key**, answers come from the Claude API, with its own search-result citations. Copy `.env.example` to `.env` and set `ANTHROPIC_API_KEY`. The model defaults to `claude-haiku-5-5`; set `FDTL_ANSWER_MODEL` to change it.

## Command line

| command | what it does |
|---|---|
| `fdtl ingest [--force]` | import the files in `corpus/sources.yaml`; unchanged files are skipped |
| `fdtl docs` | list documents with their in-force dates |
| `fdtl search "question" --as-of 2025-12-20` | the keyword, vector, fused and rerank ranks of each candidate |
| `fdtl find "a phrase"` | which passages contain a phrase (to tell extraction failures from search failures) |
| `fdtl ask "question" --as-of all` | answer through the API (needs a key) |
| `fdtl eval --name RUN` | run the 24 labelled questions in `eval/questions.yaml`, write `eval/runs/RUN/` |
| `fdtl eval --name RUN --answers` | also answer through the API |
| `fdtl eval --name RUN --saved-answers` | score the JSON replies saved in `eval/runs/RUN/answers/` |
| `fdtl why RUN QUESTION_ID` | one question's evidence at every stage |

Every eval run writes each question's full model input to `eval/runs/RUN/prompts/<id>.txt`, so the answer step can run outside the app: give the file to the model and save its JSON reply as `answers/<id>.json`, then run `--saved-answers`. A saved answer is refused if the search no longer returns the same passages.

## How it works

```
corpus/sources.yaml ─► fetch (sha256 checked) ─► extract (PyMuPDF; OCR for pages without text)
   ─► split on paragraph numbers (page, version, revision printed on the page)
   ─► Postgres: full-text + pgvector (bge-base-en-v1.5)
question + "as of" date ─► keyword top 30 ┐
                          vector top 30  ┴► reciprocal rank fusion ─► cross-encoder rerank ─► top 8
   ─► Claude, passages as search results with citations ─► answer, citations open the PDF at the page
```

The "as of" date picks the version of the rulebook that was in force. Statements (government releases, Parliament answers) are always searchable, and the model is told when one was issued after the date asked about.

## Eval results

| run | what changed | passed |
|---|---|---|
| `answers-1` | first version | 21 / 24 |
| `answers-2` | statements searchable on any date; headless passages indexed under their document title | 22 / 24 (23 before one label was tightened, see the write-up) |

Both runs used Claude Haiku 5.5 on the saved prompt files, without an API key (see the write-up, section 5).

## Layout

```
fdtl/        extract, chunk, ingest, search, answer, evaluate, api, cli
web/         React + TypeScript page (Vite)
corpus/      sources.yaml and the 7 source files
eval/        questions.yaml and the saved runs
tests/       splitter, OCR and reply-parsing tests (uv run pytest)
docs/        the write-up and screenshots
```
