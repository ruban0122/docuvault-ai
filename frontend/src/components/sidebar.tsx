"use client";

import { FileText, Loader2, Moon, Sun, Upload, Vault } from "lucide-react";
import { useRef } from "react";

import { Button } from "@/components/ui/button";
import type { Doc } from "@/lib/api";

function toggleTheme() {
  const dark = document.documentElement.classList.toggle("dark");
  localStorage.setItem("theme", dark ? "dark" : "light");
}

type Props = {
  documents: Doc[];
  uploading: boolean;
  error: string;
  onUpload: (file: File) => void;
};

export function Sidebar({ documents, uploading, error, onUpload }: Props) {
  const input = useRef<HTMLInputElement>(null);

  return (
    <aside className="flex max-h-[40dvh] shrink-0 flex-col gap-4 border-b bg-card p-4 md:max-h-none md:w-72 md:border-r md:border-b-0">
      <div className="flex items-center justify-between">
        <h1 className="flex items-center gap-2 text-lg font-semibold">
          <Vault className="size-5 text-primary" /> DocuVault AI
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
          if (file) onUpload(file);
        }}
      />
      <Button size="lg" disabled={uploading} onClick={() => input.current?.click()}>
        {uploading ? <Loader2 className="animate-spin" /> : <Upload />}
        {uploading ? "Processing..." : "Upload PDF"}
      </Button>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}

      <div className="min-h-0 overflow-y-auto">
        <h2 className="mb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">
          Documents
        </h2>
        {documents.length === 0 && <p className="text-sm text-muted-foreground">No documents yet.</p>}
        <ul className="space-y-2">
          {documents.map((doc) => (
            <li key={doc.filename} className="flex items-center gap-2 rounded-lg bg-muted px-3 py-2 text-sm">
              <FileText className="size-4 shrink-0 text-primary" />
              <span className="truncate" title={doc.filename}>{doc.filename}</span>
              <span className="ml-auto shrink-0 text-xs text-muted-foreground">{doc.pages} p.</span>
            </li>
          ))}
        </ul>
      </div>
    </aside>
  );
}
