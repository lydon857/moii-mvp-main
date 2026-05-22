"use client";

import { useState } from "react";
import { cn } from "@/lib/utils";

interface FAQItemProps {
  question: string;
  answer: string;
}

export function FAQItem({ question, answer }: FAQItemProps) {
  const [open, setOpen] = useState(false);

  return (
    <div className="border-b border-[rgb(var(--border))]">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between py-4 text-left text-base font-medium"
        aria-expanded={open}
      >
        <span>{question}</span>
        <span
          className={cn(
            "ml-4 text-xl transition-transform",
            open && "rotate-45",
          )}
          aria-hidden="true"
        >
          +
        </span>
      </button>
      {open && (
        <p className="pb-4 text-sm text-[rgb(var(--text))]/70">{answer}</p>
      )}
    </div>
  );
}
