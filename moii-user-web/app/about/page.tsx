import type { Metadata } from "next";
import Link from "next/link";
import { Button } from "@/components/Button";
import { FAQItem } from "@/components/FAQItem";

export const metadata: Metadata = {
  title: "关于 MOII",
  description: "MOII 的产品故事、4 大场景、团队简介 + 常见问题。",
};

const scenarios = [
  {
    n: "1",
    title: "游戏推荐 — 记得你的口味",
    desc: "MOII 知道你上周通宵打了 6 小时 CS2，知道你朋友最近迷上永劫无间。下次问「今晚玩点啥」，给的不是 top 10 榜单，是你真正会想试的。",
  },
  {
    n: "2",
    title: "点餐下单 — 一句话搞定",
    desc: "「来份炒饭」「老规矩」「换瓶可乐」。不用翻菜单，不用喊店员，小墨记得你不要香菜、不喝冰的。",
  },
  {
    n: "3",
    title: "余额查询 — 主动提醒",
    desc: "余额低于阈值时小墨主动提醒，避免通宵打到一半突然下机。不是冷冰冰的弹窗，是「快没钱啦，要不要续上？」",
  },
  {
    n: "4",
    title: "设备报障 — 不用走前台",
    desc: "鼠标卡了、显示器闪屏、键盘按键不灵？跟小墨说一声，故障单自动转前台 / 维修，你继续游戏。",
  },
];

const faqs = [
  {
    question: "怎么开始？",
    answer: "找接入了 MOII 的网吧或桌宠端，第一次跟小墨打招呼时告诉它你的偏好（爱玩什么 / 吃什么不吃什么），剩下交给它慢慢学。",
  },
  {
    question: "数据隐私？",
    answer: "你的对话和偏好仅用来让小墨更懂你，不会卖给第三方。具体见《隐私政策》。",
  },
  {
    question: "跨设备同步？",
    answer: "用同一邮箱注册的账号，在不同网吧或桌宠上小墨都认你（alpha 阶段跨设备记忆 6 月底完整上线）。",
  },
  {
    question: "没接入 MOII 的网吧能用吗？",
    answer: "暂时不行。alpha 期跟特定合作网吧绑定，普通用户可以来体验店试用。",
  },
];

export default function AboutPage() {
  return (
    <>
      <section className="mx-auto max-w-content px-4 py-16 sm:px-6 lg:px-8">
        <h1 className="text-4xl font-bold tracking-tight sm:text-5xl">
          为什么做 MOII？
        </h1>
        <p className="mt-6 text-lg leading-relaxed text-[rgb(var(--text))]/80">
          每家网吧都有自己的「常客」——他们的座位、口味、游戏偏好、消费节奏，老板和店员心里都有数。
          但人会换班，会忘，会忙不过来。
        </p>
        <p className="mt-4 text-lg leading-relaxed text-[rgb(var(--text))]/80">
          MOII 想做的，就是把这些「记得你」的能力数字化下来——让每位用户走进任何接入 MOII 的网吧 / 桌宠时，都能立刻被「认出」。不是冷冰冰的会员系统，而是一个会跟你闲聊的小墨。
        </p>
      </section>

      {/* 4 scenarios */}
      <section className="mx-auto max-w-page px-4 py-12 sm:px-6 lg:px-8">
        <h2 className="text-3xl font-bold tracking-tight sm:text-4xl">
          4 大场景详解
        </h2>
        <div className="mt-12 space-y-8">
          {scenarios.map((s) => (
            <div
              key={s.n}
              className="rounded-xl border border-[rgb(var(--border))] bg-white/50 p-6 dark:bg-white/5"
            >
              <div className="flex items-start gap-4">
                <span className="text-3xl font-bold text-primary">{s.n}</span>
                <div>
                  <h3 className="text-xl font-semibold">{s.title}</h3>
                  <p className="mt-2 leading-relaxed text-[rgb(var(--text))]/70">
                    {s.desc}
                  </p>
                </div>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Team placeholder */}
      <section className="mx-auto max-w-content px-4 py-12 sm:px-6 lg:px-8">
        <h2 className="text-3xl font-bold tracking-tight">团队</h2>
        <p className="mt-4 text-base text-[rgb(var(--text))]/70">
          MOII 由邓晖、陈洪印、唐超等团队成员共同打造，专注让 AI 真的「懂」用户，而不只是回答问题。
        </p>
        <p className="mt-2 text-sm text-[rgb(var(--text))]/50">
          （完整团队页 6 月上线）
        </p>
      </section>

      {/* FAQ */}
      <section className="mx-auto max-w-content px-4 py-12 sm:px-6 lg:px-8">
        <h2 className="text-3xl font-bold tracking-tight">常见问题</h2>
        <div className="mt-8">
          {faqs.map((f) => (
            <FAQItem key={f.question} {...f} />
          ))}
        </div>
      </section>

      {/* CTA */}
      <section className="mx-auto max-w-content px-4 py-16 text-center sm:px-6 lg:px-8">
        <Link href="/login">
          <Button variant="primary" size="lg">
            立即试用 →
          </Button>
        </Link>
      </section>
    </>
  );
}
