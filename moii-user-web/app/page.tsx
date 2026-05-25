import { TopNotice } from "@/components/sections/TopNotice";
import { Nav } from "@/components/sections/Nav";
import { Hero } from "@/components/sections/Hero";
import { TrustBar } from "@/components/sections/TrustBar";
import { Games } from "@/components/sections/Games";
import { Features } from "@/components/sections/Features";
import { Skills } from "@/components/sections/Skills";
import { Channels } from "@/components/sections/Channels";
import { Cta } from "@/components/sections/Cta";
import { Footer } from "@/components/sections/Footer";
import { ScrollReveal } from "@/components/ScrollReveal";

export default function HomePage() {
  return (
    <>
      <TopNotice />
      <Nav />
      {/* Hero 不包 ScrollReveal — 首屏立刻展示 */}
      <Hero />
      {/* 后面 sections 进视口才 fade + 上滑 */}
      <ScrollReveal>
        <TrustBar />
      </ScrollReveal>
      <ScrollReveal>
        <Games />
      </ScrollReveal>
      <ScrollReveal>
        <Features />
      </ScrollReveal>
      <ScrollReveal>
        <Skills />
      </ScrollReveal>
      <ScrollReveal>
        <Channels />
      </ScrollReveal>
      <ScrollReveal>
        <Cta />
      </ScrollReveal>
      <Footer />
    </>
  );
}
