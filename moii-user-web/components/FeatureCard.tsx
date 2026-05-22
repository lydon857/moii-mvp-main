interface FeatureCardProps {
  icon: string;
  title: string;
  desc: string;
}

export function FeatureCard({ icon, title, desc }: FeatureCardProps) {
  return (
    <article className="rounded-xl border border-[rgb(var(--border))] bg-white/50 p-6 transition-shadow hover:shadow-lg dark:bg-white/5">
      <div className="text-3xl" aria-hidden="true">
        {icon}
      </div>
      <h3 className="mt-4 text-lg font-semibold">{title}</h3>
      <p className="mt-2 text-sm text-[rgb(var(--text))]/70">{desc}</p>
    </article>
  );
}
