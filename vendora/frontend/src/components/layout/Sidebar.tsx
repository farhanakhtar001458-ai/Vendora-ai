'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import {
  Building2,
  FileText,
  LayoutDashboard,
  LogOut,
  PhoneCall,
  Settings2,
  ShoppingCart,
  X,
} from 'lucide-react';
import { BrandMark } from '@/components/layout/Brand';
import { cn } from '@/lib/cn';
import { formatMoney } from '@/lib/format';
import { initials } from '@/lib/format';
import type { Organization, User } from '@/types/api';

const NAV = [
  { href: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { href: '/rfqs', label: 'RFQs', icon: FileText },
  { href: '/vendors', label: 'Vendors', icon: Building2 },
  { href: '/voice', label: 'AI Voice', icon: PhoneCall },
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

  const content = (
    <div className="flex h-full w-sidebar flex-col border-r border-border bg-surface">
      <div className="flex h-topbar items-center justify-between border-b border-border px-4">
        <Link href="/dashboard" className="flex items-center gap-2" aria-label="Vendora dashboard">
          <BrandMark size={26} />
          <span className="text-[15px] font-semibold tracking-tight">Vendora</span>
        </Link>
        <button
          type="button"
          onClick={onCloseMobile}
          className="rounded p-1 text-ink-muted hover:bg-canvas lg:hidden"
          aria-label="Close navigation"
        >
          <X size={16} />
        </button>
      </div>

      <nav className="flex-1 space-y-0.5 overflow-y-auto px-3 py-4" aria-label="Main navigation">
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
              title={item.label}
            >
              <Icon size={16} className={cn(active ? 'text-accent' : 'text-ink-muted')} aria-hidden />
              <span className="truncate">{item.label}</span>
            </Link>
          );
        })}
      </nav>

      <div className="border-t border-border p-3">
        {org ? (
          <div className="mb-2 rounded-control bg-canvas px-3 py-2">
            <p className="truncate text-[12px] font-medium text-ink" title={org.name}>
              {org.name}
            </p>
            <p className="vnd-num text-[11px] text-ink-muted">
              Approval limit {formatMoney(org.approval_threshold_amount, org.currency, { compact: true })}
            </p>
          </div>
        ) : null}
        <div className="flex items-center gap-2.5 rounded-control px-1 py-1.5">
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-border bg-canvas text-[11px] font-semibold text-ink-secondary">
            {user ? initials(user.full_name) : '—'}
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-[12px] font-medium text-ink">{user?.full_name ?? 'Loading…'}</p>
            {user ? (
              <span className={cn(ROLE_TONE[user.role], 'mt-0.5')}>{user.role}</span>
            ) : null}
          </div>
          <button
            type="button"
            onClick={onSignOut}
            className="rounded p-1.5 text-ink-muted hover:bg-canvas hover:text-ink"
            aria-label="Sign out"
            title="Sign out"
          >
            <LogOut size={15} />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <>
      <div className="hidden lg:fixed lg:inset-y-0 lg:left-0 lg:z-30 lg:block">{content}</div>
      {mobileOpen ? (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div className="animate-fade-in">{content}</div>
          <button
            type="button"
            className="flex-1 bg-ink/25"
            onClick={onCloseMobile}
            aria-label="Close navigation overlay"
          />
        </div>
      ) : null}
    </>
  );
}

export { NAV };
