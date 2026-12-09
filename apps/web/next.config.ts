import path from "node:path";
import type { NextConfig } from "next";

// Where /api/* is forwarded. Local dev: the uvicorn API. Docker: the "api" service (set at build time in the Dockerfile).
const API_URL = process.env.API_URL ?? "http://localhost:8000";

const securityHeaders = [
  { key: "X-Frame-Options", value: "SAMEORIGIN" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // Standalone bundle only for the Docker image (set in apps/web/Dockerfile); it needs symlinks, which Windows blocks.
  ...(process.env.NEXT_STANDALONE === "1" ? { output: "standalone" as const, outputFileTracingRoot: path.join(__dirname, "../..") } : {}),
  poweredByHeader: false,
  transpilePackages: ["@tenderpulse/api-client", "@tenderpulse/ui-tokens"],
  // Same-origin proxy: the browser talks to /api/*, so the httpOnly refresh cookie stays first-party.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/:path*` }];
  },
  async redirects() {
    return [{ source: "/", destination: "/dashboard", permanent: false }];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
