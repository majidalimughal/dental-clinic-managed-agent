import type { NextConfig } from "next";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";

/**
 * The project keeps a single `.env` at the repository root (shared with the
 * backend). Only NEXT_PUBLIC_API_URL is read from it. No other variable, and
 * certainly no secret, is exposed to the browser bundle.
 */
function readPublicApiUrl(): string {
  if (process.env.NEXT_PUBLIC_API_URL) return process.env.NEXT_PUBLIC_API_URL;
  const rootEnv = path.resolve(process.cwd(), "..", ".env");
  if (existsSync(rootEnv)) {
    const line = readFileSync(rootEnv, "utf8")
      .split(/\r?\n/)
      .find((l) => l.trim().startsWith("NEXT_PUBLIC_API_URL="));
    const value = line?.split("=").slice(1).join("=").trim().replace(/^["']|["']$/g, "");
    if (value) return value;
  }
  return "http://localhost:8000";
}

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  env: {
    NEXT_PUBLIC_API_URL: readPublicApiUrl(),
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Frame-Options", value: "DENY" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        ],
      },
    ];
  },
};

export default nextConfig;
