'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Sidebar } from '@/components/layout/Sidebar';
import { ToastProvider } from '@/components/ui/Toaster';
import { cachedUser } from '@/lib/api';
import { useSession } from '@/lib/useSession';

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { user, org, ready, signOut } = useSession({ requireAuth: true });
  const [mobileOpen, setMobileOpen] = useState(false);

  // Block the brief flash of app chrome for visitors with no session at all.
  // Tokens live in HttpOnly cookies (invisible to JS), so the cached profile
  // is only a hint — the authoritative check is /auth/me in useSession.
  useEffect(() => {
    if (typeof window === 'undefined') return;
    if (!cachedUser()) {
      const target = `${window.location.pathname}${window.location.search}`;
      router.replace(`/login?next=${encodeURIComponent(target)}`);
    }
  }, [router]);

  if (!ready) {
    return (
      <div className="min-h-screen bg-canvas p-6">
        <ShellSkeleton />
      </div>
    );
  }

  return (
    <ToastProvider>
      <div className="min-h-screen bg-canvas">
        <Sidebar
          user={user}
          org={org}
          onSignOut={() => void signOut()}
          mobileOpen={mobileOpen}
          onCloseMobile={() => setMobileOpen(false)}
        />
        <div className="lg:pl-sidebar">
          <TopBar onOpenMobile={() => setMobileOpen(true)} />
          <main className="vnd-page mx-auto max-w-[1400px]">
            {ready ? children : <ShellSkeleton />}
          </main>
        </div>
      </div>
    </ToastProvider>
  );
}

function TopBar({ onOpenMobile }: { onOpenMobile: () => void }) {
  return (
    <header className="sticky top-0 z-20 flex h-topbar items-center gap-3 border-b border-border bg-surface/95 px-6 backdrop-blur lg:hidden">
      <button
        type="button"
        onClick={onOpenMobile}
        className="vnd-btn-secondary h-8 px-2"
        aria-label="Open navigation"
      >
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
          <path d="M3 6h18M3 12h18M3 18h18" strokeLinecap="round" />
        </svg>
      </button>
      <span className="text-[14px] font-semibold tracking-tight">Vendora</span>
    </header>
  );
}

function ShellSkeleton() {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Loading workspace">
      <div className="space-y-2">
        <div className="vnd-skeleton h-6 w-56" />
        <div className="vnd-skeleton h-3.5 w-80" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="vnd-card-padded">
            <div className="vnd-skeleton h-3 w-24" />
            <div className="vnd-skeleton mt-4 h-7 w-32" />
          </div>
        ))}
      </div>
      <div className="vnd-card h-72" />
    </div>
  );
}
