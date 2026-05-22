import type { Metadata } from "next";
import { Inter } from "next/font/google";
import { Header } from "@/components/Header";
import { Footer } from "@/components/Footer";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], display: "swap" });

export const metadata: Metadata = {
  title: {
    default: "MOII — 你的网吧 AI 小伙伴",
    template: "%s · MOII",
  },
  description:
    "MOII 是接入网吧的 AI 助手，记得你爱玩 LOL，记得你喝可乐不要冰。游戏推荐 / 点餐 / 充值 / 报障，一句话搞定。",
  keywords: ["MOII", "网吧 AI 助手", "智能小墨", "游戏推荐", "AI 客服"],
  authors: [{ name: "MOII Team" }],
  openGraph: {
    title: "MOII — 你的网吧 AI 小伙伴",
    description: "记得你的口味，记得你的偏好，懂你的 AI 小墨。",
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
      <body className={inter.className}>
        <Header />
        <main>{children}</main>
        <Footer />
      </body>
    </html>
  );
}
