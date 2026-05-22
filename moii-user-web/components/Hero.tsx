import Link from "next/link";
import { Button } from "./Button";

interface HeroProps {
  headline: string;
  sub: string;
  primaryCta: { label: string; href: string };
  secondaryCta?: { label: string; href: string };
}

export function Hero({ headline, sub, primaryCta, secondaryCta }: HeroProps) {
  return (
    <section className="mx-auto max-w-page px-4 py-20 text-center sm:px-6 sm:py-28 lg:px-8 lg:py-32">
      <h1 className="text-4xl font-bold tracking-tight sm:text-5xl lg:text-6xl">
        {headline}
      </h1>
      <p className="mx-auto mt-6 max-w-content text-lg text-[rgb(var(--text))]/70 sm:text-xl">
        {sub}
      </p>
      <div className="mt-10 flex items-center justify-center gap-4">
        <Link href={primaryCta.href}>
          <Button variant="primary" size="lg">
            {primaryCta.label}
          </Button>
        </Link>
        {secondaryCta && (
          <Link href={secondaryCta.href}>
            <Button variant="ghost" size="lg">
              {secondaryCta.label}
            </Button>
          </Link>
        )}
      </div>
    </section>
  );
}
