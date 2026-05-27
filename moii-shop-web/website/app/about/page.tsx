import type { Metadata } from "next";
import { SITE_NAME } from "@/lib/constants";
import Breadcrumb from "@/components/breadcrumb";

export const metadata: Metadata = {
  title: "关于我们",
};

export default function AboutPage() {
  return (
    <main className="relative z-10 min-h-screen px-4 py-20">
      <div className="max-w-page mx-auto pt-20">
        <Breadcrumb items={[{ label: "关于我们" }]} />
        <h1 className="h-display text-4xl md:text-6xl">关于 MOII</h1>
      </div>
    </main>
  );
}
