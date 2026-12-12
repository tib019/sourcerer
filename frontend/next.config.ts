import type { NextConfig } from "next";

/**
 * Security-Header für alle Seiten. Die CSP erlaubt Netzwerkzugriffe nur auf das
 * eigene Backend und Supabase (Login) — beide Werte kommen zur Build-Zeit aus
 * denselben NEXT_PUBLIC_-Variablen wie der Client-Code.
 * 'unsafe-inline' bei Skripten braucht Next.js für sein Inline-Bootstrapping,
 * bei Styles Mermaid für das gerenderte SVG.
 */
function origin(url: string | undefined): string | null {
  if (!url) return null;
  try {
    return new URL(url).origin;
  } catch {
    return null;
  }
}

const apiOrigin = origin(process.env.NEXT_PUBLIC_API_URL) ?? "http://localhost:8000";
const supabaseOrigin = origin(process.env.NEXT_PUBLIC_SUPABASE_URL);

const csp = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob: https://avatars.githubusercontent.com",
  "font-src 'self' data:",
  "media-src 'self' data: blob:",
  `connect-src 'self' ${[apiOrigin, supabaseOrigin].filter(Boolean).join(" ")}`,
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "object-src 'none'",
].join("; ");

const nextConfig: NextConfig = {
  poweredByHeader: false,
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "Content-Security-Policy", value: csp },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        ],
      },
    ];
  },
};

export default nextConfig;
