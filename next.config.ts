import type { NextConfig } from "next";

const PYTHON_BACKEND_URL = (process.env.PYTHON_BACKEND_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

const nextConfig: NextConfig = {
  experimental: {
    // Allow local Ollama gemma4:12b cold-loads / inference through Next.js rewrite proxy
    proxyTimeout: 120_000,
  },
  turbopack: {
    root: process.cwd(),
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
        source: "/api/:path*",
        destination: `${PYTHON_BACKEND_URL}/api/:path*`,
      },
    ];
  },
};

export default nextConfig;
