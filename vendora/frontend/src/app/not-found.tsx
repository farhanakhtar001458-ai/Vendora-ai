import Link from 'next/link';
import { BrandMark } from '@/components/layout/Brand';

export default function NotFound() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-4 bg-canvas px-6 text-center">
      <BrandMark size={34} />
      <p className="vnd-label">404 · Not found</p>
      <h1 className="vnd-page-title">This page is not part of your workspace</h1>
      <p className="max-w-sm text-[13px] leading-6 text-ink-secondary">
        The link may be stale, or the record may belong to another organisation.
      </p>
      <Link href="/dashboard" className="vnd-btn-primary mt-2">
        Back to dashboard
      </Link>
    </main>
  );
}
