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

  async headers() {
    return [
      {
        source: '/(.*)',
        headers: [
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
        ],
      },
    ];
  },
};

export default nextConfig;
