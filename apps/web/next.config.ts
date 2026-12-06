import type { NextConfig } from "next";

const BACKEND_URL =
  process.env.BACKEND_INTERNAL_URL ||
  process.env.NEXT_PUBLIC_API_BASE_URL ||
  "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  webpack(config, { dev }) {
    if (dev) {
      // Avoid multi-GB PackFileCacheStrategy .pack deserialization OOMs on Windows (e.g. monaco-editor)
      config.cache = { type: "memory" };
    }
    return config;
  },
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${BACKEND_URL}/api/:path*`,
      },
      {
        source: "/auth/:path*",
        destination: `${BACKEND_URL}/auth/:path*`,
      },
      {
        source: "/health/:path*",
        destination: `${BACKEND_URL}/health/:path*`,
      },
      {
        source: "/webhooks/:path*",
        destination: `${BACKEND_URL}/webhooks/:path*`,
      },
    ];
  },
};

export default nextConfig;
