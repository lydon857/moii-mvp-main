import type { Metadata } from "next";
import { ScrollProgress } from "@/components/ScrollProgress";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "MOII · 电竞馆里的 AI 好队友",
    template: "%s · MOII",
  },
  description:
    "MOII 是为电竞玩家打造的 AI 伙伴。查余额、报故障、点美食、推游戏、问攻略、找队友 —— 一句话搞定。",
  keywords: [
    "MOII",
    "电竞馆 AI",
    "网吧 AI 助手",
    "AI 电竞搭子",
    "游戏推荐",
    "AI 客服",
  ],
  authors: [{ name: "MOII Team" }],
  openGraph: {
    title: "MOII · 电竞馆里的 AI 好队友",
    description: "住在电竞馆里、懂你也懂游戏的 AI 伙伴。",
    locale: "zh_CN",
    type: "website",
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="zh-CN">
      <body className="relative">
        {/* 顶部滚动进度条 */}
        <ScrollProgress />
        {/* 三层全屏背景 — z-0/z-1 */}
        <div className="ambient" aria-hidden="true" />
        <div className="grid-bg" aria-hidden="true" />
        <div className="noise" aria-hidden="true" />
        {children}
      </body>
    </html>
  );
}
