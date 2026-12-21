"use client";

import Image from "next/image";
import { FileText, Loader2, LogOut, MessageSquare, Moon, Plus, Sun, Trash2, Upload } from "lucide-react";
import { useRef } from "react";

import { Button } from "@/components/ui/button";
import type { Conversation, Doc } from "@/lib/api";
import { supabase } from "@/lib/supabase";

function toggleTheme() {
  const dark = document.documentElement.classList.toggle("dark");
  localStorage.setItem("theme", dark ? "dark" : "light");
}

const heading = "mb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase";

type Props = {
  documents: Doc[];
  conversations: Conversation[];
  activeConversation: string | null;
  uploading: boolean;
  error: string;
  email: string;
  onUpload: (file: File) => void;
  onDelete: (filename: string) => void;
  onOpenConversation: (id: string | null) => void;
  onDeleteConversation: (id: string) => void;
};

export function Sidebar(props: Props) {
  const { documents, conversations, activeConversation, uploading, error, email } = props;
  const input = useRef<HTMLInputElement>(null);

  return (
    <aside className="flex max-h-[40dvh] shrink-0 flex-col gap-4 overflow-y-auto border-b bg-card p-4 md:max-h-none md:w-72 md:border-r md:border-b-0">
      <div className="flex items-center justify-between">
        <h1 className="flex items-center gap-2 text-lg font-semibold">
          <Image src="/logo-icon.png" alt="" width={28} height={28} className="rounded-md" /> DocuVault AI
        </h1>
        <Button variant="ghost" size="icon" onClick={toggleTheme} aria-label="Switch light or dark mode">
          <Sun className="hidden dark:block" />
          <Moon className="dark:hidden" />
        </Button>
      </div>

      <input
        ref={input}
        type="file"
        accept="application/pdf,.pdf"
        className="hidden"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = ""; // lets the same file be picked again
          if (file) props.onUpload(file);
        }}
      />
      <Button size="lg" disabled={uploading} onClick={() => input.current?.click()}>
        {uploading ? <Loader2 className="animate-spin" /> : <Upload />}
        {uploading ? "Processing..." : "Upload PDF"}
      </Button>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}

      <section>
        <h2 className={heading}>Documents</h2>
        {documents.length === 0 && <p className="text-sm text-muted-foreground">No documents yet.</p>}
        <ul className="space-y-2">
          {documents.map((doc) => (
            <li key={doc.filename} className="flex items-center gap-2 rounded-lg bg-muted px-3 py-2 text-sm">
              <FileText className="size-4 shrink-0 text-primary" />
              <span className="truncate" title={doc.filename}>{doc.filename}</span>
              <span className="ml-auto shrink-0 text-xs text-muted-foreground">{doc.pages} p.</span>
              <Button variant="ghost" size="icon-xs" aria-label={`Delete ${doc.filename}`} onClick={() => props.onDelete(doc.filename)}>
                <Trash2 />
              </Button>
            </li>
          ))}
        </ul>
      </section>

      <section>
        <div className="flex items-center justify-between">
          <h2 className={heading}>Chats</h2>
          <Button variant="ghost" size="xs" className="-mt-2" onClick={() => props.onOpenConversation(null)}>
            <Plus /> New chat
          </Button>
        </div>
        {conversations.length === 0 && <p className="text-sm text-muted-foreground">No chats yet.</p>}
        <ul className="space-y-1">
          {conversations.map((chat) => (
            <li
              key={chat.id}
              className={`group flex items-center gap-1 rounded-lg text-sm ${chat.id === activeConversation ? "bg-muted" : "hover:bg-muted/60"}`}
            >
              <button
                className="flex min-w-0 flex-1 items-center gap-2 px-3 py-2 text-left"
                aria-current={chat.id === activeConversation}
                onClick={() => props.onOpenConversation(chat.id)}
              >
                <MessageSquare className="size-4 shrink-0 text-muted-foreground" />
                <span className="truncate" title={chat.title}>{chat.title}</span>
              </button>
              <Button variant="ghost" size="icon-xs" aria-label={`Delete chat ${chat.title}`} onClick={() => props.onDeleteConversation(chat.id)}>
                <Trash2 />
              </Button>
            </li>
          ))}
        </ul>
      </section>

      <div className="mt-auto flex items-center gap-2 border-t pt-3 text-sm">
        <span className="truncate text-muted-foreground" title={email}>{email}</span>
        <Button variant="ghost" size="sm" className="ml-auto" onClick={() => supabase.auth.signOut()}>
          <LogOut /> Log out
        </Button>
      </div>
    </aside>
  );
}
