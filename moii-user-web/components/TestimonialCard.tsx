interface TestimonialCardProps {
  quote: string;
  author: string;
  context?: string;
}

export function TestimonialCard({ quote, author, context }: TestimonialCardProps) {
  return (
    <figure className="rounded-xl border border-[rgb(var(--border))] bg-white/50 p-6 dark:bg-white/5">
      <blockquote className="text-base leading-relaxed text-[rgb(var(--text))]">
        “{quote}”
      </blockquote>
      <figcaption className="mt-4 text-sm text-[rgb(var(--text))]/60">
        — {author}
        {context && <span className="ml-1">· {context}</span>}
      </figcaption>
    </figure>
  );
}
