/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // EdgeOne Pages 部署：静态 export（A 路线纯静态营销，无 SSR/API routes）
  // 产 out/ 目录，可直接上 EdgeOne Pages / CDN
  output: "export",
  // next/image 在静态 export 下不能跑 image optimization，关闭
  images: { unoptimized: true },
  // 静态 export 强制 trailingSlash 让 EdgeOne CDN 路由更稳
  trailingSlash: true,
};

module.exports = nextConfig;
