import type { NextConfig } from "next";
const backend = (
  process.env.API_PROXY_TARGET || "http://127.0.0.1:8000"
).replace(/\/$/, "");
const isDev = process.env.NODE_ENV === "development";

// Cross-origin API (NEXT_PUBLIC_API_URL) must be allowed explicitly; same-origin /api/v1 is 'self'.
let apiOrigin = "";
try {
  if (process.env.NEXT_PUBLIC_API_URL)
    apiOrigin = new URL(process.env.NEXT_PUBLIC_API_URL).origin;
} catch {
  apiOrigin = "";
}

// "Without nonces" policy from the Next.js CSP guide: keeps static rendering while blocking
// third-party scripts, framing, and exfiltration of session cookies to foreign origins.
const contentSecurityPolicy = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
  "img-src 'self' blob: data:",
  "font-src 'self' data: https://fonts.gstatic.com",
  `connect-src 'self'${apiOrigin ? " " + apiOrigin : ""}${isDev ? " ws: wss:" : ""}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: contentSecurityPolicy },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  {
    key: "Permissions-Policy",
    value: "camera=(), microphone=(), geolocation=(), payment=()",
  },
  // Browsers ignore HSTS on plain HTTP, so this only takes effect behind TLS.
  { key: "Strict-Transport-Security", value: "max-age=31536000" },
];

const nextConfig: NextConfig = {
  poweredByHeader: false,
  async headers() {
    return [{ source: "/(.*)", headers: securityHeaders }];
  },
  async rewrites() {
    return [
      { source: "/api/v1/:path*", destination: backend + "/api/v1/:path*" },
    ];
  },
};
export default nextConfig;
