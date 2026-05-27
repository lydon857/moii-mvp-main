/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // EdgeOne Pages 部署：静态 export
  output: "export",
  // next/image 在静态 export 下禁用自动优化
  images: { unoptimized: true },
  // 静态 export 强制 trailingSlash
  trailingSlash: true,
};

module.exports = nextConfig;
