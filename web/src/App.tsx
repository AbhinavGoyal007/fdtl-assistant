import { useEffect, useMemo, useState } from "react";
import { ask, AskResponse, Candidate, Citation, DocumentInfo, listDocuments, pageUrl } from "./api";

// Questions from the labelled set, with their dates. Without an API key, the server replays the
// answers saved in the eval runs for exactly these questions and dates.
const EXAMPLES: { q: string; asOf?: string }[] = [
  { q: "How much weekly rest must a pilot get?" },
  { q: "How many landings can a pilot make in a flight duty that encroaches on night duty?" },
  { q: "Is IndiGo still exempt from the night duty rules?" },
  { q: "Did IndiGo have to follow the night duty limits on 20 December 2025?", asOf: "2025-12-20" },
  { q: "By what date did airlines have to move from the 2019 rules to the new rules?", asOf: "2024-02-15" },
  { q: "Is there still a fixed date by which airlines must move from the 2019 rules to the new rules?", asOf: "2024-04-15" },
];

const LIBRARY_NAMES: Record<string, string> = {
  "dgca-car": "DGCA rulebook (CAR)",
  "dgca-order": "DGCA orders and letters",
  parliament: "Parliament answers",
  government: "Government statements",
};

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

function formatDate(iso: string | null): string {
  if (!iso) return "";
  return new Date(iso + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

export default function App() {
  const [question, setQuestion] = useState(EXAMPLES[0].q);
  const [mode, setMode] = useState<"date" | "all">("date");
  const [date, setDate] = useState(today());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AskResponse | null>(null);
  const [docs, setDocs] = useState<DocumentInfo[]>([]);
  const [viewing, setViewing] = useState<{ documentId: string; page: number; label: string } | null>(null);
  const [tab, setTab] = useState<"answer" | "library">("answer");

  useEffect(() => {
    listDocuments().then(setDocs).catch((e: Error) => setError(e.message));
    // A link such as /?q=...&as_of=2025-12-20 (or as_of=all) asks the question on load.
    const params = new URLSearchParams(window.location.search);
    const q = params.get("q");
    if (q) {
      const scope = params.get("as_of") || today();
      if (scope === "all") setMode("all");
      else setDate(scope);
      submit(q, scope);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function submit(text = question, scope: string = mode === "all" ? "all" : date) {
    if (!text.trim()) return;
    setQuestion(text);
    setBusy(true);
    setError(null);
    setTab("answer");
    try {
      const response = await ask(text, scope);
      setResult(response);
      const first = response.answer?.citations[0];
      if (first) open(first);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function open(c: Citation) {
    setViewing({ documentId: c.document_id, page: c.page_start, label: `${c.short_title}, p. ${c.page_start}` });
  }

  return (
    <div className="shell">
      <header>
        <div>
          <h1>FDTL research assistant</h1>
          <p className="sub">India's pilot duty and rest rules, with the version and page behind every answer.</p>
        </div>
        <nav>
          <button className={tab === "answer" ? "on" : ""} onClick={() => setTab("answer")}>Ask</button>
          <button className={tab === "library" ? "on" : ""} onClick={() => setTab("library")}>
            Library ({docs.length})
          </button>
        </nav>
      </header>

      <main>
        <section className="left">
          {tab === "answer" ? (
            <>
              <form
                className="ask"
                onSubmit={(e) => {
                  e.preventDefault();
                  submit();
                }}
              >
                <textarea value={question} onChange={(e) => setQuestion(e.target.value)} rows={2} />
                <div className="controls">
                  <label>
                    <input type="radio" checked={mode === "date"} onChange={() => setMode("date")} /> Rules as of
                  </label>
                  <input type="date" value={date} disabled={mode !== "date"} onChange={(e) => setDate(e.target.value)} />
                  <label>
                    <input type="radio" checked={mode === "all"} onChange={() => setMode("all")} /> All versions
                  </label>
                  <button type="submit" disabled={busy}>{busy ? "Searching…" : "Ask"}</button>
                </div>
                <div className="examples">
                  {EXAMPLES.map(({ q, asOf }) => (
                    <button
                      type="button"
                      key={q}
                      disabled={busy}
                      onClick={() => {
                        const scope = asOf ?? today();
                        setMode("date");
                        setDate(scope);
                        submit(q, scope);
                      }}
                    >
                      {q}
                      {asOf && <span className="chip-date"> · as of {formatDate(asOf)}</span>}
                    </button>
                  ))}
                </div>
              </form>

              {error && <div className="error">{error}</div>}
              {result && <Result result={result} onOpen={open} />}
            </>
          ) : (
            <Library docs={docs} onOpen={(d) => setViewing({ documentId: d.id, page: 1, label: d.short_title })} />
          )}
        </section>

        <aside className="viewer">
          {viewing ? (
            <>
              <div className="viewer-bar">
                <span>{viewing.label}</span>
                <a href={pageUrl(viewing.documentId, viewing.page)} target="_blank" rel="noreferrer">Open in new tab</a>
              </div>
              <iframe key={`${viewing.documentId}-${viewing.page}`} src={pageUrl(viewing.documentId, viewing.page)} title="source" />
            </>
          ) : (
            <div className="viewer-empty">Click a citation to open the source page here.</div>
          )}
        </aside>
      </main>
    </div>
  );
}

function Result({ result, onOpen }: { result: AskResponse; onOpen: (c: Citation) => void }) {
  const citations = result.answer?.citations ?? [];
  const byNumber = useMemo(() => new Map(citations.map((c) => [c.number, c])), [citations]);
  return (
    <div className="result">
      <div className="scope">
        {result.as_of ? `Rules in force on ${formatDate(result.as_of)}` : "Every version in the library"}
      </div>
      {result.error && <div className="error">{result.error}</div>}
      {result.note && <div className="note">{result.note}</div>}
      {result.answer && (
        <div className="answer">
          {result.answer.segments.map((seg, i) => (
            <span key={i}>
              {seg.text}
              {seg.citations.map((n) => (
                <button key={n} className="cite" onClick={() => byNumber.get(n) && onOpen(byNumber.get(n)!)}>
                  {n}
                </button>
              ))}
            </span>
          ))}
        </div>
      )}
      {citations.length > 0 && (
        <ol className="sources">
          {citations.map((c) => (
            <li key={c.number}>
              <button className="source" onClick={() => onOpen(c)}>
                <span className="num">{c.number}</span>
                <span className="body">
                  <strong>{c.short_title}</strong>
                  <span className="where">
                    {c.section ? `para ${c.section} · ` : ""}page {c.page_start}
                  </span>
                  <q>{c.cited_text.trim()}</q>
                </span>
              </button>
            </li>
          ))}
        </ol>
      )}
      <Stages candidates={result.candidates} sent={result.sent} cited={new Set(citations.map((c) => c.passage_id))} />
      <div className="meta">
        {result.answer && `${result.answer.model} · ${(result.answer.latency_ms / 1000).toFixed(1)} s · `}
        search {Object.values(result.timings_ms).reduce((a, b) => a + b, 0)} ms · trace {result.trace}
      </div>
    </div>
  );
}

function Stages({ candidates, sent, cited }: { candidates: Candidate[]; sent: string[]; cited: Set<string> }) {
  const sentSet = new Set(sent);
  const rows = [...candidates].sort((a, b) => (a.rerank_rank ?? 999) - (b.rerank_rank ?? 999)).slice(0, 12);
  return (
    <details className="stages" open={new URLSearchParams(window.location.search).has("stages")}>
      <summary>How these passages were found</summary>
      <table>
        <thead>
          <tr>
            <th>Rerank</th>
            <th>Keyword</th>
            <th>Vector</th>
            <th>Passage</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((c) => (
            <tr key={c.passage_id} className={sentSet.has(c.passage_id) ? "sent" : ""}>
              <td>{c.rerank_rank ?? "–"}</td>
              <td>{c.keyword_rank ?? "–"}</td>
              <td>{c.vector_rank ?? "–"}</td>
              <td>
                <div className="pid">
                  {c.short_title} {c.section ? `· para ${c.section}` : ""} · p. {c.page_start} {c.ocr ? "· OCR" : ""}
                </div>
                <div className="snip">{c.text.slice(0, 160)}…</div>
              </td>
              <td className="tags">
                {cited.has(c.passage_id) ? "cited" : sentSet.has(c.passage_id) ? "sent" : ""}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

function Library({ docs, onOpen }: { docs: DocumentInfo[]; onOpen: (d: DocumentInfo) => void }) {
  const groups = Object.keys(LIBRARY_NAMES).map((key) => ({ key, items: docs.filter((d) => d.library === key) }));
  return (
    <div className="library">
      {groups
        .filter((g) => g.items.length)
        .map((g) => (
          <div key={g.key}>
            <h2>{LIBRARY_NAMES[g.key]}</h2>
            {g.items.map((d) => (
              <button key={d.id} className="doc" onClick={() => onOpen(d)}>
                <strong>{d.short_title}</strong>
                <span>
                  {d.version_label ? `${d.version_label} · ` : ""}issued {formatDate(d.issued_on)}
                  {d.in_force_to ? ` · replaced ${formatDate(d.in_force_to)}` : ""}
                </span>
                <span className="small">
                  {d.pages} pages · {d.passages} passages{d.ocr_pages ? ` · ${d.ocr_pages} pages read with OCR` : ""}
                </span>
                {d.notes && <span className="small note">{d.notes}</span>}
              </button>
            ))}
          </div>
        ))}
    </div>
  );
}
