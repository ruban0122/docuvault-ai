"use client";

import type { Session } from "@supabase/supabase-js";
import { Loader2, SendHorizontal } from "lucide-react";
import { FormEvent, useEffect, useRef, useState } from "react";

import { AuthForm } from "@/components/auth-form";
import { Message, type ChatMessage } from "@/components/message";
import { Sidebar } from "@/components/sidebar";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { ask, deleteDocument, listDocuments, uploadDocument, type Doc } from "@/lib/api";
import { supabase } from "@/lib/supabase";

export default function Page() {
  // undefined = still checking, null = logged out
  const [session, setSession] = useState<Session | null | undefined>(undefined);

  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => setSession(data.session));
    const { data } = supabase.auth.onAuthStateChange((_event, next) => setSession(next));
    return () => data.subscription.unsubscribe();
  }, []);

  if (session === undefined) return null;
  if (!session) return <AuthForm />;
  // key: a different user gets a fresh workspace with no leftover messages.
  return <Workspace key={session.user.id} email={session.user.email ?? ""} />;
}

function Workspace({ email }: { email: string }) {
  const [documents, setDocuments] = useState<Doc[]>([]);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    listDocuments().then(setDocuments).catch((error) => setUploadError(error.message));
  }, []);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [messages, asking]);

  async function upload(file: File) {
    setUploading(true);
    setUploadError("");
    try {
      await uploadDocument(file);
      setDocuments(await listDocuments());
    } catch (error) {
      setUploadError((error as Error).message);
    }
    setUploading(false);
  }

  async function remove(filename: string) {
    if (!confirm(`Delete ${filename}? This cannot be undone.`)) return;
    setUploadError("");
    try {
      await deleteDocument(filename);
      setDocuments(await listDocuments());
    } catch (error) {
      setUploadError((error as Error).message);
    }
  }

  const canAsk = documents.length > 0 && !asking && question.trim().length >= 3;

  function add(message: Omit<ChatMessage, "id">) {
    setMessages((previous) => [...previous, { ...message, id: previous.length }]);
  }

  async function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!canAsk) return;
    const text = question.trim();
    setQuestion("");
    setAsking(true);
    add({ role: "user", text });
    try {
      const result = await ask(text);
      add({ role: "assistant", text: result.answer, citations: result.citations });
    } catch (error) {
      add({ role: "error", text: (error as Error).message });
      setQuestion(text); // so the user can retry without retyping
    }
    setAsking(false);
  }

  return (
    <div className="flex h-dvh flex-col md:flex-row">
      <Sidebar
        documents={documents}
        uploading={uploading}
        error={uploadError}
        email={email}
        onUpload={upload}
        onDelete={remove}
      />

      <main className="flex min-h-0 flex-1 flex-col">
        <div className="flex-1 overflow-y-auto p-4" aria-live="polite">
          <div className="mx-auto flex max-w-2xl flex-col gap-5">
            {messages.length === 0 && (
              <div className="pt-12 text-center md:pt-24">
                <h2 className="text-2xl font-semibold">Ask your documents anything</h2>
                <p className="mt-2 text-muted-foreground">
                  {documents.length === 0
                    ? "Upload a PDF to start. Every answer cites its source."
                    : "Ask about a specific fact. Every answer cites its source."}
                </p>
              </div>
            )}
            {messages.map((message) => <Message key={message.id} message={message} />)}
            {asking && (
              <p className="flex items-center gap-2 text-sm text-muted-foreground">
                <Loader2 className="size-4 animate-spin" /> Searching your documents...
              </p>
            )}
            <div ref={bottom} />
          </div>
        </div>

        <form onSubmit={submit} className="border-t p-4">
          <div className="mx-auto flex max-w-2xl items-end gap-2">
            <Textarea
              value={question}
              maxLength={1000}
              rows={1}
              aria-label="Your question"
              placeholder={documents.length ? "Ask a question..." : "Upload a PDF first"}
              disabled={documents.length === 0}
              className="max-h-40 min-h-11 resize-none"
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault();
                  submit();
                }
              }}
            />
            <Button type="submit" size="icon-lg" disabled={!canAsk} aria-label="Send question">
              <SendHorizontal />
            </Button>
          </div>
        </form>
      </main>
    </div>
  );
}
