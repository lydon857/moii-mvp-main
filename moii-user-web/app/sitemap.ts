import type { MetadataRoute } from "next";

/**
 * [陈洪印 review #161 P1#3] 用 Next.js 14 App Router 动态 sitemap，
 * 域名由 NEXT_PUBLIC_SITE_URL env 注入，避免 moii.app 未确定时硬编码错误目标。
 *
 * EdgeOne Pages 部署时设 prod 域名；本地 / 预览默认 http://localhost:3000。
 */
export default function sitemap(): MetadataRoute.Sitemap {
  const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";
  return [
    {
      url: `${siteUrl}/`,
      changeFrequency: "weekly",
      priority: 1.0,
    },
  ];
}
