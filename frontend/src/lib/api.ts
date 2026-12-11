export type Doc = { filename: string; pages: number };
export type Citation = { id: number; filename: string; page: number; excerpt: string };
export type Answer = { answer: string; citations: Citation[] };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, init).catch(() => null);
  const body = await response?.json().catch(() => null);
  if (!response?.ok || body === null) {
    const detail = typeof body?.detail === "string" ? body.detail : null;
    throw new Error(detail ?? "Cannot reach the server. Is the backend running?");
  }
  return body as T;
}

export const listDocuments = () => request<Doc[]>("/documents");

export function uploadDocument(file: File) {
  const form = new FormData();
  form.append("file", file);
  return request<Doc>("/documents", { method: "POST", body: form });
}

export const ask = (question: string) =>
  request<Answer>("/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
