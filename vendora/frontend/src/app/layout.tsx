import type { Metadata, Viewport } from 'next';

// Self-hosted variable fonts (no third-party requests at build or runtime).
import '@fontsource-variable/inter';
import '@fontsource-variable/jetbrains-mono';

import './globals.css';
import { ThemeProvider } from '@/components/ui/ThemeProvider';

export const metadata: Metadata = {
  title: {
    default: 'Vendora — Premium AI Vendor Marketplace',
    template: '%s · Vendora',
  },
  description:
    'Vendora runs your sourcing cycle end to end: AI vendor discovery, RFQ dispatch, quote parsing, landed-cost comparison, AI negotiation and GST-compliant purchase orders.',
  applicationName: 'Vendora',
  icons: { icon: '/favicon.svg' },
};

export const viewport: Viewport = {
  themeColor: '#0B0F19',
  width: 'device-width',
  initialScale: 1,
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark" suppressHydrationWarning>
      <body className="min-h-screen bg-canvas font-sans text-ink">
        <ThemeProvider>{children}</ThemeProvider>
      </body>
    </html>
  );
}
