import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  reactStrictMode: true,
  images: { unoptimized: true },
  serverExternalPackages: ["pg", "@prisma/adapter-pg"],
};

export default nextConfig;
