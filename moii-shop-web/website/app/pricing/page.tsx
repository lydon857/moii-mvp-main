import type { Metadata } from "next";
import { SITE_NAME } from "@/lib/constants";
import Breadcrumb from "@/components/breadcrumb";

export const metadata: Metadata = {
  title: "定价方案",
};

export default function PricingPage() {
  return (
    <main className="relative z-10 min-h-screen px-4 py-20">
      <div className="max-w-page mx-auto pt-20">
        <Breadcrumb items={[{ label: "定价方案" }]} />
        <h1 className="h-display text-4xl md:text-6xl">定价方案</h1>
      </div>
    </main>
  );
}
