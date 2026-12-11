import { supabase } from "@/lib/supabase";

export type Doc = { filename: string; pages: number };
export type Citation = { id: number; filename: string; page: number; excerpt: string };
export type Answer = { answer: string; citations: Citation[] };

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  // Send the login token so the backend knows who is asking.
  const headers = await authHeaders(init.headers);

  const response = await fetch(`/api${path}`, { ...init, headers }).catch(() => null);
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

export const deleteDocument = (filename: string) =>
  request(`/documents/${encodeURIComponent(filename)}`, { method: "DELETE" });

export type Conversation = { id: string; title: string };
export type StoredMessage = { role: "user" | "assistant"; content: string; citations: Citation[] };
type Done = Answer & { conversation_id: string };

async function authHeaders(extra?: HeadersInit) {
  const { data } = await supabase.auth.getSession();
  const headers = new Headers(extra);
  if (data.session) headers.set("Authorization", `Bearer ${data.session.access_token}`);
  return headers;
}

export const listConversations = () => request<Conversation[]>("/conversations");
export const getMessages = (id: string) => request<StoredMessage[]>(`/conversations/${id}/messages`);
export const deleteConversation = (id: string) => request(`/conversations/${id}`, { method: "DELETE" });

/** Asks a question and calls onText with each new piece of the answer as it arrives. */
export async function askStream(question: string, conversationId: string | null, onText: (piece: string) => void): Promise<Done> {
  const response = await fetch("/api/ask", {
    method: "POST",
    headers: await authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify({ question, conversation_id: conversationId }),
  }).catch(() => null);
  if (!response?.ok || !response.body) {
    const body = await response?.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : "Cannot reach the server. Is the backend running?");
  }

  // The server sends one JSON object per line. A network chunk can end
  // mid-line, so we keep the unfinished part in "buffer" until the rest arrives.
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines.filter(Boolean)) {
      const event = JSON.parse(line);
      if (event.type === "delta") onText(event.text);
      else if (event.type === "error") throw new Error(event.detail);
      else if (event.type === "done") return event as Done;
    }
  }
  throw new Error("The answer was cut off. Please try again.");
}
