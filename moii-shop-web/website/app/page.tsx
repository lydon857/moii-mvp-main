import type { Metadata } from "next";
import { HERO, SITE_NAME } from "@/lib/constants";

export const metadata: Metadata = {
  title: "首页",
};

export default function HomePage() {
  return (
    <main className="relative z-10 min-h-screen flex flex-col items-center justify-center px-4 py-20">
      <h1 className="h-display text-5xl md:text-7xl text-center">
        {HERO.headline}
      </h1>
    </main>
  );
}
