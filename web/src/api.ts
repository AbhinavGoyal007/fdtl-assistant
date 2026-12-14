export type Citation = {
  number: number;
  passage_id: string;
  document_id: string;
  short_title: string;
  section: string | null;
  page_start: number;
  page_end: number;
  cited_text: string;
  file_name: string;
};

export type Candidate = {
  passage_id: string;
  document_id: string;
  short_title: string;
  library: string;
  version_label: string | null;
  issued_on: string | null;
  section: string | null;
  page_start: number;
  text: string;
  ocr: boolean;
  keyword_rank: number | null;
  vector_rank: number | null;
  fused_rank: number | null;
  rerank_rank: number | null;
  rerank_score: number | null;
};

export type AskResponse = {
  question: string;
  as_of: string | null;
  answer: {
    segments: { text: string; citations: number[] }[];
    citations: Citation[];
    model: string;
    latency_ms: number;
  } | null;
  error: string | null;
  note: string | null;
  sent: string[];
  candidates: Candidate[];
  timings_ms: Record<string, number>;
  trace: string;
};

export type DocumentInfo = {
  id: string;
  library: string;
  title: string;
  short_title: string;
  issuer: string;
  version_label: string | null;
  issued_on: string | null;
  in_force_from: string | null;
  in_force_to: string | null;
  superseded_by: string | null;
  url: string;
  pages: number;
  ocr_pages: number;
  passages: number;
  notes: string | null;
};

async function readError(response: Response): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body.detail === "string") return body.detail;
  } catch {
    /* not JSON */
  }
  return `The server answered ${response.status}.`;
}

export async function ask(question: string, asOf: string): Promise<AskResponse> {
  const response = await fetch("/api/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, as_of: asOf }),
  });
  if (!response.ok) throw new Error(await readError(response));
  return response.json();
}

export async function listDocuments(): Promise<DocumentInfo[]> {
  const response = await fetch("/api/documents");
  if (!response.ok) throw new Error(await readError(response));
  return response.json();
}

export function pageUrl(documentId: string, page: number): string {
  return `/api/files/${encodeURIComponent(documentId)}#page=${page}`;
}
