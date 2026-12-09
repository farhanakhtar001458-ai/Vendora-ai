'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import {
  Building2,
  FileText,
  LayoutDashboard,
  LogOut,
  Phone,
  Settings2,
  ShoppingCart,
  Sparkles,
  Sun,
  Moon,
  X,
} from 'lucide-react';
import { BrandMark } from '@/components/layout/Brand';
import { cn } from '@/lib/cn';
import { initials } from '@/lib/format';
import { useTheme } from '@/components/ui/ThemeProvider';
import type { Organization, User } from '@/types/api';

const NAV = [
  { href: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { href: '/vendors', label: 'Vendors', icon: Building2 },
  { href: '/assistant', label: 'AI Assistant', icon: Sparkles },
  { href: '/calls', label: 'AI Calls', icon: Phone },
  { href: '/rfqs', label: 'RFQs', icon: FileText },
  { href: '/purchase-orders', label: 'Purchase Orders', icon: ShoppingCart },
  { href: '/settings', label: 'Team & Settings', icon: Settings2 },
] as const;

const ROLE_TONE: Record<User['role'], string> = {
  ADMIN: 'vnd-pill-accent',
  BUYER: 'vnd-pill-neutral',
  APPROVER: 'vnd-pill-success',
};

export function Sidebar({
  user,
  org,
  onSignOut,
  mobileOpen,
  onCloseMobile,
}: {
  user: User | null;
  org: Organization | null;
  onSignOut: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}) {
  const pathname = usePathname();
  const { theme, toggle } = useTheme();

  const content = (
    <div className="vnd-glass-strong flex h-full w-sidebar flex-col border-r border-border">
      {/* Brand */}
      <div className="flex h-topbar items-center justify-between border-b border-border px-5">
        <Link href="/dashboard" className="flex items-center gap-2.5" aria-label="Vendora dashboard">
          <BrandMark size={28} />
          <div className="leading-tight">
            <span className="block text-[15px] font-semibold tracking-tight">Vendora</span>
            <span className="block text-[10px] font-medium uppercase tracking-[0.14em] text-ink-muted">
              Marketplace
            </span>
          </div>
        </Link>
        <button
          type="button"
          onClick={onCloseMobile}
          className="rounded-control p-1.5 text-ink-muted transition-colors hover:bg-surface-2 hover:text-ink lg:hidden"
          aria-label="Close navigation"
        >
          <X size={18} />
        </button>
      </div>

      {/* Nav */}
      <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4" aria-label="Primary">
        <p className="vnd-label px-3 pb-2">Workspace</p>
        {NAV.map((item) => {
          const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={onCloseMobile}
              aria-current={active ? 'page' : undefined}
              className={cn('vnd-nav-item', active && 'vnd-nav-item-active')}
            >
              <Icon size={16} className={cn(active ? 'text-brand' : 'text-ink-muted')} aria-hidden />
              {item.label}
            </Link>
          );
        })}
      </nav>

      {/* Footer: theme + user */}
      <div className="space-y-3 border-t border-border p-3">
        <button
          type="button"
          onClick={toggle}
          className="vnd-nav-item w-full justify-between"
          aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} mode`}
        >
          <span className="flex items-center gap-2.5">
            {theme === 'dark' ? <Sun size={16} className="text-ink-muted" aria-hidden /> : <Moon size={16} className="text-ink-muted" aria-hidden />}
            {theme === 'dark' ? 'Light mode' : 'Dark mode'}
          </span>
          <span className="vnd-num text-[11px] text-ink-muted">{theme === 'dark' ? 'Dark' : 'Light'}</span>
        </button>

        {user && (
          <div className="flex items-center gap-3 rounded-control border border-border bg-surface-2 p-2.5">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full vnd-ai-gradient text-[12px] font-semibold text-white">
              {initials(user.full_name)}
            </span>
            <div className="min-w-0 flex-1 leading-tight">
              <p className="truncate text-[13px] font-medium text-ink">{user.full_name}</p>
              <p className="truncate text-[11px] text-ink-muted">{org?.name ?? 'Organization'}</p>
            </div>
            <span className={cn('vnd-pill', ROLE_TONE[user.role])}>{user.role}</span>
          </div>
        )}
        <button
          type="button"
          onClick={onSignOut}
          className="vnd-nav-item w-full justify-center text-ink-muted hover:text-danger"
        >
          <LogOut size={15} aria-hidden />
          Sign out
        </button>
      </div>
    </div>
  );

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-ink/40 backdrop-blur-sm lg:hidden"
          onClick={onCloseMobile}
          aria-hidden
        />
      )}
      <aside className="fixed inset-y-0 left-0 z-50 hidden lg:block">{content}</aside>
      {mobileOpen && (
        <div className="fixed inset-y-0 left-0 z-50 w-sidebar animate-slide-in lg:hidden">{content}</div>
      )}
    </>
  );
}
