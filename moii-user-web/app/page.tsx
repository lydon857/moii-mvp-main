import Link from "next/link";
import { Hero } from "@/components/Hero";
import { FeatureCard } from "@/components/FeatureCard";
import { TestimonialCard } from "@/components/TestimonialCard";
import { Button } from "@/components/Button";

const features = [
  {
    icon: "🎮",
    title: "游戏推荐",
    desc: "根据你最近玩过的、想试的、朋友在玩的，给你最匹配的游戏",
  },
  {
    icon: "🍔",
    title: "食物点单",
    desc: "「来份炒饭」就行，小墨知道你不要香菜",
  },
  {
    icon: "💳",
    title: "余额查询",
    desc: "实时余额 + 主动提醒，不会突然没钱中断游戏",
  },
  {
    icon: "🔧",
    title: "设备报障",
    desc: "鼠标坏了？跟小墨说，前台立刻收到通知",
  },
];

const testimonials = [
  {
    quote: "上次玩到一半小墨说我余额快没了，主动问我要不要充——比我自己还操心。",
    author: "小李",
    context: "通宵党",
  },
  {
    quote: "记得我不吃香菜，每次点炒饭都默认去香菜，省心。",
    author: "阿凯",
    context: "重度餐饮用户",
  },
  {
    quote: "鼠标卡了跟小墨吐槽两句，五分钟前台就来换了，比走前台快多了。",
    author: "大头",
    context: "电竞角排位",
  },
];

export default function HomePage() {
  return (
    <>
      <Hero
        headline="MOII — 你的网吧 AI 小伙伴"
        sub="记得你爱玩 LOL，记得你喝可乐不要冰。在每家接入 MOII 的网吧，都有一个懂你的小墨。"
        primaryCta={{ label: "立即体验 →", href: "/login" }}
        secondaryCta={{ label: "了解更多", href: "/about" }}
      />

      {/* Features */}
      <section className="mx-auto max-w-page px-4 py-16 sm:px-6 lg:px-8">
        <h2 className="text-center text-3xl font-bold tracking-tight sm:text-4xl">
          MOII 能做什么
        </h2>
        <div className="mt-12 grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-4">
          {features.map((f) => (
            <FeatureCard key={f.title} {...f} />
          ))}
        </div>
      </section>

      {/* Testimonials */}
      <section className="bg-black/[0.02] py-16 dark:bg-white/[0.02]">
        <div className="mx-auto max-w-page px-4 sm:px-6 lg:px-8">
          <h2 className="text-center text-3xl font-bold tracking-tight sm:text-4xl">
            用户怎么说
          </h2>
          <div className="mt-12 grid grid-cols-1 gap-6 md:grid-cols-3">
            {testimonials.map((t) => (
              <TestimonialCard key={t.author} {...t} />
            ))}
          </div>
        </div>
      </section>

      {/* Footer CTA */}
      <section className="mx-auto max-w-content px-4 py-20 text-center sm:px-6 lg:px-8">
        <h2 className="text-3xl font-bold tracking-tight sm:text-4xl">
          准备好了？
        </h2>
        <p className="mt-4 text-lg text-[rgb(var(--text))]/70">
          一封邮件 + 一次登录，小墨就开始认识你。
        </p>
        <div className="mt-8">
          <Link href="/login">
            <Button variant="primary" size="lg">
              立即体验 →
            </Button>
          </Link>
        </div>
      </section>
    </>
  );
}
