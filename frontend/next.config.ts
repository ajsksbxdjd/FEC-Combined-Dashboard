import type { NextConfig } from "next";

// 127.0.0.1, not "localhost": on Windows "localhost" is tried over IPv6 first,
// the backend only listens on IPv4, and under load the proxy then sometimes
// gives up with ECONNREFUSED (seen on an upload through the proxy, 2026-11-26).
const BACKEND_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8001";

const nextConfig: NextConfig = {
  // Raise the body-size cap for the Next.js dev proxy (belt-and-suspenders).
  // File uploads bypass this anyway by going direct to the backend via XHR.
  experimental: {
    serverActions: {
      bodySizeLimit: "500mb",
    },
    // The dev proxy (rewrites below) cuts request bodies at 10 MB and gives up
    // after 30 s by default. Uploads from another computer go via this proxy
    // (groups of up to 40 MB; lib/api.ts PROXY_MAX_BYTES matches this limit).
    middlewareClientMaxBodySize: "100mb",
    proxyTimeout: 300_000,
  },
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${BACKEND_URL}/api/:path*` },
      { source: "/uploads/:path*", destination: `${BACKEND_URL}/uploads/:path*` },
    ];
  },
};

export default nextConfig;
