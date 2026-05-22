/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // EdgeOne Pages 部署：standalone output 体积小
  // 等 supabase auth 接入后 standalone 不影响 SSR auth callback
  output: "standalone",
};

module.exports = nextConfig;
