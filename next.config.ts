import type { NextConfig } from "next";

const engineUrl = process.env.ENGINE_URL ?? "http://127.0.0.1:8765";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [
      {
        source: "/engine/:path*",
        destination: `${engineUrl}/:path*`,
      },
    ];
  },
};

export default nextConfig;
