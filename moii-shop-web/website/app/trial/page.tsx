import type { Metadata } from "next";
import { TRIAL_FORM } from "@/lib/constants";
import Breadcrumb from "@/components/breadcrumb";

export const metadata: Metadata = {
  title: "申请试用",
};

export default function TrialPage() {
  return (
    <main className="relative z-10 min-h-screen px-4 py-20">
      <div className="max-w-page mx-auto pt-20">
        <Breadcrumb items={[{ label: "申请试用" }]} />
        <h1 className="h-display text-4xl md:text-6xl">
          {TRIAL_FORM.title}
        </h1>
      </div>
    </main>
  );
}
