import type { Metadata, Viewport } from 'next';

// Self-hosted variable fonts (no third-party requests at build or runtime).
import '@fontsource-variable/inter';
import '@fontsource-variable/jetbrains-mono';

import './globals.css';

export const metadata: Metadata = {
  title: {
    default: 'Vendora — Autonomous B2B Procurement',
    template: '%s · Vendora',
  },
  description:
    'Vendora runs your RFQ cycle end to end: dispatch, AI quote parsing, landed-cost comparison, counter-offer drafting and GST-compliant purchase orders.',
  applicationName: 'Vendora',
  icons: { icon: '/favicon.svg' },
};

export const viewport: Viewport = {
  themeColor: '#F8FAFC',
  width: 'device-width',
  initialScale: 1,
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="min-h-screen bg-canvas font-sans text-ink">{children}</body>
    </html>
  );
}
