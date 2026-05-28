import type { Metadata } from "next";
import { Nav } from "@/components/Nav";
import { TopNotice } from "@/components/TopNotice";
import { Hero } from "@/components/Hero";
import { TrustBar } from "@/components/TrustBar";
import { Features } from "@/components/Features";
import { Video } from "@/components/Video";
import { RoiCalculator } from "@/components/RoiCalculator";
import { Testimonials } from "@/components/Testimonials";
import { Pricing } from "@/components/Pricing";
import { FAQ } from "@/components/FAQ";
import { CTA } from "@/components/CTA";
import { Footer } from "@/components/Footer";
import { TrialForm } from "@/components/TrialForm";

export const metadata: Metadata = {
  title: "MOII 店长版 - 网吧运营的智能搭子",
  description: "AI 驱动的网吧管理系统，帮助店长降本增效、提升运营效率。",
};

export default function HomePage() {
  return (
    <>
      <TopNotice />
      <Nav />
      <Hero />
      <TrustBar />
      <Features />
      <Video />
      <RoiCalculator />
      <Testimonials />
      <Pricing />
      <FAQ />
      <CTA />

      {/* 详细试用申请表单 */}
      <section
        id="trial"
        className="relative z-10 py-24 bg-gradient-to-b from-transparent via-violet/[0.05] to-transparent"
      >
        <div className="max-w-2xl mx-auto px-6">
          <div className="text-center mb-12">
            <h2 className="h-display text-[40px] sm:text-[48px] mb-6">
              立即申请试用
            </h2>
            <p className="text-[18px] text-mute">
              填写信息后，我们会在 24 小时内与您联系，安排产品演示。
            </p>
          </div>

          <div className="card p-8 sm:p-12">
            <TrialForm />
          </div>
        </div>
      </section>

      <Footer />
    </>
  );
}
