'use client';

import { BrandMark } from '@/components/layout/Brand';

export default function GlobalError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <html lang="en">
      <body className="flex min-h-screen flex-col items-center justify-center gap-4 bg-canvas px-6 text-center font-sans text-ink">
        <BrandMark size={34} />
        <p className="text-[11px] font-medium uppercase tracking-widest text-ink-secondary">Unexpected error</p>
        <h1 className="text-[24px] font-semibold tracking-tight">Vendora hit an error</h1>
        <p className="max-w-md text-[13px] leading-6 text-ink-secondary">
          Nothing was sent to your vendors. Retry, and if it keeps happening share the reference below with your admin.
        </p>
        <p className="rounded border border-border bg-surface px-2 py-1 font-mono text-[11px] text-ink-muted">
          {error.digest ?? error.message}
        </p>
        <button
          type="button"
          onClick={reset}
          className="mt-2 inline-flex h-9 items-center rounded-lg bg-ink px-4 text-[13px] font-medium text-white"
        >
          Try again
        </button>
      </body>
    </html>
  );
}
