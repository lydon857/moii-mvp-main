import type { Metadata } from "next";
import { ScrollProgress } from "@/components/ScrollProgress";
import "./globals.css";

// [陈洪印 review #161 P1#3] 域名由 NEXT_PUBLIC_SITE_URL env 注入，避免 moii.app 未确定时硬编码错误 canonical
// 本地 / 预览环境默认 http://localhost:3000；EdgeOne 部署时设 prod 域名
const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: {
    default: "MOII · 电竞馆里的 AI 好队友",
    template: "%s · MOII",
  },
  description:
    "MOII 是为电竞玩家打造的 AI 伙伴。查余额、报故障、点饮料、推游戏、问攻略、找队友 —— 一句话搞定。住在电竞馆里、懂你也懂游戏。",
  keywords: [
    "MOII",
    "电竞馆 AI",
    "网吧 AI 助手",
    "AI 电竞搭子",
    "游戏推荐",
    "AI 客服",
    "电竞 AI",
    "智能助手",
  ],
  authors: [{ name: "MOII Team" }],
  creator: "MOII Technology",
  publisher: "MOII Technology",
  formatDetection: {
    email: false,
    address: false,
    telephone: false,
  },
  // [陈洪印 review #161 P1#2] 移除 og-image / twitter image — public/og-image.png 还不存在，
  // 当前引用会导致社交分享 404。待真实 OG 图设计上线后再补 images 配置。
  openGraph: {
    title: "MOII · 电竞馆里的 AI 好队友",
    description: "住在电竞馆里、懂你也懂游戏的 AI 伙伴。",
    url: SITE_URL,
    siteName: "MOII",
    locale: "zh_CN",
    type: "website",
  },
  twitter: {
    card: "summary",
    title: "MOII · 电竞馆里的 AI 好队友",
    description: "住在电竞馆里、懂你也懂游戏的 AI 伙伴。",
  },
  robots: {
    index: true,
    follow: true,
    googleBot: {
      index: true,
      follow: true,
      "max-image-preview": "large",
      "max-snippet": -1,
    },
  },
  alternates: {
    canonical: SITE_URL,
  },
};

const STRUCTURED_DATA = {
  "@context": "https://schema.org",
  "@type": "WebSite",
  name: "MOII",
  alternateName: "MOII · 电竞馆里的 AI 好队友",
  url: SITE_URL,
  description:
    "MOII 是为电竞玩家打造的 AI 伙伴。住在电竞馆里、懂你也懂游戏的 AI 伙伴。",
  inLanguage: "zh-CN",
  publisher: {
    "@type": "Organization",
    name: "MOII Technology",
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="zh-CN">
      <head>
        {/* JSON-LD 结构化数据（提高 SEO 富搜索结果） */}
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{
            __html: JSON.stringify(STRUCTURED_DATA),
          }}
        />
      </head>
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
