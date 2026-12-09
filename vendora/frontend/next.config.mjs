/** @type {import('next').NextConfig} */
const backendInternal = process.env.BACKEND_INTERNAL_URL || 'http://127.0.0.1:8000';

const nextConfig = {
  output: 'standalone',
  reactStrictMode: true,
  poweredByHeader: false,
  eslint: { ignoreDuringBuilds: true },
  experimental: { optimizePackageImports: ['lucide-react'] },

  /**
   * The browser only ever talks to the Next.js origin: `/api/*`, `/webhooks/*`,
   * `/health` and `/ready` are proxied server-side to FastAPI. This keeps the
   * preview host working (no localhost calls from the browser) and lets the app
   * run same-origin behind a single domain in production.
   */
  async rewrites() {
    return [
      { source: '/api/:path*', destination: `${backendInternal}/api/:path*` },
      { source: '/webhooks/:path*', destination: `${backendInternal}/webhooks/:path*` },
      { source: '/health', destination: `${backendInternal}/health` },
      { source: '/ready', destination: `${backendInternal}/ready` },
    ];
  },

  /**
   * Security headers for every response.
   *
   * CSP note: the Next.js App Router emits inline flight-data scripts, so
   * `script-src` permits 'unsafe-inline' — but every other directive is locked
   * down (`connect-src 'self'` blocks data exfiltration, `frame-ancestors
   * 'none'` blocks clickjacking, `object-src 'none'` blocks plugin abuse).
   */
  async headers() {
    return [
      {
        source: '/(.*)',
        headers: [
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'X-Frame-Options', value: 'DENY' },
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
          { key: 'Permissions-Policy', value: 'geolocation=(), microphone=(), camera=()' },
          { key: 'Cross-Origin-Opener-Policy', value: 'same-origin' },
          {
            key: 'Strict-Transport-Security',
            value: 'max-age=63072000; includeSubDomains',
          },
          {
            key: 'Content-Security-Policy',
            value: [
              "default-src 'self'",
              "script-src 'self' 'unsafe-inline'",
              "style-src 'self' 'unsafe-inline'",
              "img-src 'self' data: blob:",
              "font-src 'self' data:",
              "connect-src 'self'",
              "frame-ancestors 'none'",
              "object-src 'none'",
              "base-uri 'self'",
              "form-action 'self'",
              "manifest-src 'self'",
            ].join('; '),
          },
        ],
      },
    ];
  },
};

export default nextConfig;
