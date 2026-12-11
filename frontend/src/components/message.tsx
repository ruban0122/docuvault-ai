"use client";

import { Sparkles } from "lucide-react";
import { motion } from "motion/react";

import type { Citation } from "@/lib/api";

export type ChatMessage = {
  id: number;
  role: "user" | "assistant" | "error";
  text: string;
  citations?: Citation[];
};

export function Message({ message }: { message: ChatMessage }) {
  const isUser = message.role === "user";
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      className={isUser ? "flex justify-end" : "flex gap-3"}
    >
      {!isUser && <Sparkles className="mt-1 size-4 shrink-0 text-primary" />}
      <div className={isUser ? "max-w-[85%] rounded-2xl bg-primary px-4 py-2 text-primary-foreground" : "min-w-0 flex-1"}>
        <p className={`break-words whitespace-pre-wrap ${message.role === "error" ? "text-destructive" : ""}`}>
          {message.text}
        </p>
        {message.citations?.map((citation) => (
          // <details> gives a click-to-open excerpt with no extra code.
          <details key={citation.id} className="mt-2 rounded-lg border bg-card px-3 py-2 text-sm">
            <summary className="cursor-pointer text-primary">
              [{citation.id}] {citation.filename}, page {citation.page}
            </summary>
            <p className="mt-2 break-words text-muted-foreground">{citation.excerpt}</p>
          </details>
        ))}
      </div>
    </motion.div>
  );
}
