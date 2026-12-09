'use client';

import * as React from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { motion } from 'framer-motion';
import {
  ArrowUpRight,
  Bot,
  Building2,
  FileText,
  Handshake,
  Phone,
  Plus,
  Search,
  Sparkles,
  TrendingDown,
  Wallet,
  Gauge,
} from 'lucide-react';
import { BentoCard, BentoCardHeader } from '@/components/ui/BentoCard';
import { VendorAvatar } from '@/components/ui/VendorAvatar';
import { Skeleton, EmptyState } from '@/components/ui/primitives';
import { api } from '@/lib/api';
import { RFQ_STATUS_STYLES } from '@/lib/constants';
import { formatMoney, formatPercent, relativeTime } from '@/lib/format';
import { cn } from '@/lib/cn';
import { useSession } from '@/lib/useSession';
import type { DashboardSummary, Rfq, Vendor, CallSession, AuditLog } from '@/types/api';

const fadeUp = {
  initial: { opacity: 0, y: 10 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.35, ease: [0.32, 0.72, 0, 1] as const },
};

export default function DashboardPage() {
  const { user, org } = useSession();
  const router = useRouter();

  const [summary, setSummary] = React.useState<DashboardSummary | null>(null);
  const [vendors, setVendors] = React.useState<Vendor[]>([]);
  const [rfqs, setRfqs] = React.useState<Rfq[]>([]);
  const [calls, setCalls] = React.useState<CallSession[]>([]);
  const [audit, setAudit] = React.useState<AuditLog[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const [query, setQuery] = React.useState('');

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [dash, vendorPage, rfqPage, callPage, auditPage] = await Promise.all([
        api.dashboard(),
        api.listVendors({ limit: 8, include_archived: false }),
        api.listRfqs({ limit: 8 }),
        api.listCalls({ limit: 5 }),
        api.auditLogs({ limit: 6 }),
      ]);
      setSummary(dash);
      setVendors(vendorPage.items);
      setRfqs(rfqPage.items);
      setCalls(callPage.items);
      setAudit(auditPage.items);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  const greeting = React.useMemo(() => {
    const hour = new Date().getHours();
    if (hour < 12) return 'Good morning';
    if (hour < 18) return 'Good afternoon';
    return 'Good evening';
  }, []);

  const recommended = React.useMemo(
    () => [...vendors].sort((a, b) => b.rating - a.rating).slice(0, 4),
    [vendors],
  );

  const activeNegotiations = React.useMemo(
    () => rfqs.filter((r) => r.status === 'NEGOTIATING' || r.status === 'UNDER_REVIEW').slice(0, 4),
    [rfqs],
  );

  const filteredVendors = React.useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    return vendors.filter(
      (v) =>
        v.company_name.toLowerCase().includes(q) ||
        (v.category ?? '').toLowerCase().includes(q) ||
        (v.city ?? '').toLowerCase().includes(q),
    );
  }, [query, vendors]);

  const aiActivity = React.useMemo(() => {
    const items: Array<{ id: string; label: string; detail: string; time: string; icon: React.ElementType }> = [];
    for (const call of calls) {
      items.push({
        id: `call-${call.id}`,
        label: `AI call · ${call.vendor_name}`,
        detail: call.status === 'COMPLETED' ? `Completed · ${call.negotiation_status}` : call.status,
        time: relativeTime(call.started_at),
        icon: Phone,
      });
    }
    for (const entry of audit) {
      if (/QUOTE_PARSED|NEGOTIATION_DRAFTED|QUOTE_RECEIVED/.test(entry.action)) {
        items.push({
          id: `audit-${entry.id}`,
          label: entry.action.replace(/_/g, ' ').toLowerCase(),
          detail: entry.entity_type,
          time: relativeTime(entry.created_at),
          icon: Bot,
        });
      }
    }
    return items.sort((a, b) => b.time.localeCompare(a.time)).slice(0, 5);
  }, [calls, audit]);

  return (
    <div>
      {/* ---- Welcome + AI search ---- */}
      <motion.div {...fadeUp} className="mb-6">
        <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="vnd-label mb-1.5">{org?.name ?? 'Workspace'}</p>
            <h1 className="vnd-page-title">
              {greeting}, {user?.full_name?.split(' ')[0] ?? 'there'}
            </h1>
            <p className="mt-1.5 max-w-xl text-[13px] text-ink-secondary">
              Your sourcing pipeline at a glance — discover vendors, track quotations and let the AI handle the calls.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => router.push('/rfqs')} className="vnd-btn-secondary">
              <FileText size={15} aria-hidden /> New RFQ
            </button>
            <button type="button" onClick={() => router.push('/calls')} className="vnd-btn-primary">
              <Phone size={15} aria-hidden /> AI Call
            </button>
          </div>
        </div>

        {/* AI vendor search */}
        <div className="vnd-glass-strong rounded-card p-2 pl-3">
          <div className="flex items-center gap-2.5">
            <Search size={17} className="shrink-0 text-ink-muted" aria-hidden />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search vendors by name, category or city — or ask the AI assistant…"
              className="h-10 flex-1 bg-transparent text-[14px] text-ink placeholder:text-ink-muted focus:outline-none"
              aria-label="Search vendors"
            />
            <button
              type="button"
              onClick={() => router.push(`/assistant?q=${encodeURIComponent(query)}`)}
              className="vnd-btn-primary h-9 shrink-0"
            >
              <Sparkles size={14} aria-hidden /> AI Search
            </button>
          </div>
          {query.trim() && (
            <div className="mt-2 flex flex-wrap gap-2 border-t border-border pt-2">
              {filteredVendors.length ? (
                filteredVendors.slice(0, 6).map((v) => (
                  <Link
                    key={v.id}
                    href={`/vendors?vendor=${v.id}`}
                    className="inline-flex items-center gap-2 rounded-control border border-border bg-surface px-2.5 py-1 text-[12px] transition-colors hover:border-brand/40"
                  >
                    <VendorAvatar name={v.company_name} size={20} />
                    <span className="font-medium">{v.company_name}</span>
                    {v.category ? <span className="text-ink-muted">· {v.category}</span> : null}
                  </Link>
                ))
              ) : (
                <span className="text-[12px] text-ink-muted">No vendors match “{query}”.</span>
              )}
            </div>
          )}
        </div>
      </motion.div>

      {error && (
        <div className="mb-4 rounded-card border border-danger/30 bg-danger/10 px-4 py-3 text-[13px] text-danger">
          {error}
        </div>
      )}

      {loading ? (
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {Array.from({ length: 4 }).map((_, i) => (
              <Skeleton key={i} className="h-28 rounded-card" />
            ))}
          </div>
          <Skeleton className="h-64 rounded-card" />
        </div>
      ) : (
        <div className="space-y-4">
          {/* ---- KPI row ---- */}
          <motion.div {...fadeUp} className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <KpiTile
              icon={FileText}
              accent="brand"
              label="Active RFQs"
              value={String(summary?.active_rfqs ?? 0)}
              sub={`${summary?.quotes_received ?? 0} quotations received`}
            />
            <KpiTile
              icon={Gauge}
              accent="accent"
              label="Avg. Quote Confidence"
              value={`${Math.round((summary?.avg_quote_confidence ?? 0) * 100)}%`}
              sub="AI parse quality"
            />
            <KpiTile
              icon={Wallet}
              accent="success"
              label="Total PO Value"
              value={formatMoney(summary?.total_po_value ?? 0, summary?.currency)}
              sub={`${summary?.approved_po_count ?? 0} purchase orders issued`}
            />
            <KpiTile
              icon={TrendingDown}
              accent="warning"
              label="Avg. Savings"
              value={formatPercent(summary?.avg_savings_percent ?? 0)}
              sub={`${formatMoney(summary?.savings_amount ?? 0, summary?.currency)} saved`}
            />
          </motion.div>

          {/* ---- Main bento grid ---- */}
          <div className="grid gap-4 xl:grid-cols-3">
            {/* Recommended vendors */}
            <motion.div {...fadeUp} className="xl:col-span-2">
              <BentoCard accent="brand">
                <BentoCardHeader
                  icon={Building2}
                  title="Recommended vendors"
                  description="Top-rated partners in your workspace"
                  action={
                    <Link href="/vendors" className="vnd-btn-ghost h-8">
                      View all <ArrowUpRight size={14} aria-hidden />
                    </Link>
                  }
                />
                {recommended.length ? (
                  <div className="grid gap-2 sm:grid-cols-2">
                    {recommended.map((v) => (
                      <Link
                        key={v.id}
                        href={`/vendors?vendor=${v.id}`}
                        className="group flex items-center gap-3 rounded-control border border-border bg-surface-2 p-3 transition-all hover:border-brand/30 hover:bg-surface"
                      >
                        <VendorAvatar name={v.company_name} size={36} />
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-[13px] font-semibold">{v.company_name}</p>
                          <p className="truncate text-[11px] text-ink-muted">
                            {v.category ?? '—'} · {v.city ?? '—'}
                          </p>
                        </div>
                        <span className="vnd-num flex items-center gap-0.5 text-[12px] font-semibold text-warning">
                          ★ {Number(v.rating).toFixed(1)}
                        </span>
                      </Link>
                    ))}
                  </div>
                ) : (
                  <EmptyState icon={Building2} title="No vendors yet" description="Add vendors to start sourcing." />
                )}
              </BentoCard>
            </motion.div>

            {/* AI activity */}
            <motion.div {...fadeUp}>
              <BentoCard accent="accent">
                <BentoCardHeader icon={Bot} title="AI activity" description="Calls & automated actions" />
                {aiActivity.length ? (
                  <ul className="space-y-1">
                    {aiActivity.map((item) => {
                      const Icon = item.icon;
                      return (
                        <li
                          key={item.id}
                          className="flex items-center gap-3 rounded-control p-2 transition-colors hover:bg-surface-2"
                        >
                          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control bg-accent/10 text-accent">
                            <Icon size={15} aria-hidden />
                          </span>
                          <div className="min-w-0 flex-1">
                            <p className="truncate text-[12px] font-medium">{item.label}</p>
                            <p className="truncate text-[11px] text-ink-muted">{item.detail}</p>
                          </div>
                          <span className="vnd-num shrink-0 text-[11px] text-ink-muted">{item.time}</span>
                        </li>
                      );
                    })}
                  </ul>
                ) : (
                  <EmptyState icon={Bot} title="No AI activity" description="Run an AI call or dispatch an RFQ." />
                )}
              </BentoCard>
            </motion.div>

            {/* Active negotiations */}
            <motion.div {...fadeUp} className="xl:col-span-2">
              <BentoCard accent="success">
                <BentoCardHeader
                  icon={Handshake}
                  title="Active negotiations"
                  description="RFQs in review or negotiation"
                />
                {activeNegotiations.length ? (
                  <ul className="divide-y divide-border">
                    {activeNegotiations.map((r) => (
                      <li key={r.id}>
                        <Link
                          href={`/rfqs/${r.id}`}
                          className="flex items-center gap-3 py-3 transition-colors hover:bg-surface-2"
                        >
                          <div className="min-w-0 flex-1">
                            <p className="truncate text-[13px] font-medium">{r.title}</p>
                            <p className="vnd-num text-[11px] text-ink-muted">{r.rfq_code}</p>
                          </div>
                          <span className={cn('vnd-pill', RFQ_STATUS_STYLES[r.status] ?? 'vnd-pill-neutral')}>
                            {r.status}
                          </span>
                          <ArrowUpRight size={15} className="text-ink-muted" aria-hidden />
                        </Link>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState icon={Handshake} title="No active negotiations" description="Negotiations appear here automatically." />
                )}
              </BentoCard>
            </motion.div>

            {/* Price comparison summary / savings */}
            <motion.div {...fadeUp}>
              <BentoCard accent="success">
                <BentoCardHeader
                  icon={TrendingDown}
                  title="Savings summary"
                  description="Best-value vs highest landed cost"
                />
                <div className="mb-3 flex items-end justify-between">
                  <div>
                    <p className="vnd-num text-[26px] font-semibold leading-none text-success">
                      {formatPercent(summary?.avg_savings_percent ?? 0)}
                    </p>
                    <p className="mt-1 text-[11px] text-ink-muted">avg. savings per decision</p>
                  </div>
                  <p className="vnd-num text-[13px] text-ink-secondary">
                    {formatMoney(summary?.savings_amount ?? 0, summary?.currency)}
                  </p>
                </div>
                <SavingsBars series={summary?.savings_series ?? []} currency={summary?.currency ?? 'INR'} />
              </BentoCard>
            </motion.div>

            {/* Recent quotations feed */}
            <motion.div {...fadeUp} className="xl:col-span-2">
              <BentoCard accent="brand">
                <BentoCardHeader
                  icon={FileText}
                  title="Recent quotations"
                  description="Latest RFQs and their quote activity"
                  action={
                    <Link href="/rfqs" className="vnd-btn-ghost h-8">
                      All RFQs <ArrowUpRight size={14} aria-hidden />
                    </Link>
                  }
                />
                {summary?.recent_rfqs?.length ? (
                  <ul className="divide-y divide-border">
                    {summary.recent_rfqs.map((r) => (
                      <li key={r.id}>
                        <Link
                          href={`/rfqs/${r.id}`}
                          className="flex items-center gap-3 py-3 transition-colors hover:bg-surface-2"
                        >
                          <div className="min-w-0 flex-1">
                            <p className="truncate text-[13px] font-medium">{r.title}</p>
                            <p className="vnd-num text-[11px] text-ink-muted">
                              {r.rfq_code} · {r.quote_count} quotes · {r.vendor_count} vendors
                            </p>
                          </div>
                          {r.lowest_landed_cost != null ? (
                            <span className="vnd-num text-[12px] font-medium text-success">
                              {formatMoney(r.lowest_landed_cost, r.target_currency)}
                            </span>
                          ) : null}
                          <span className={cn('vnd-pill', RFQ_STATUS_STYLES[r.status] ?? 'vnd-pill-neutral')}>
                            {r.status}
                          </span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <EmptyState icon={FileText} title="No quotations yet" description="Create an RFQ to see quotes here." />
                )}
              </BentoCard>
            </motion.div>

            {/* Quick actions */}
            <motion.div {...fadeUp}>
              <BentoCard accent="accent" glass>
                <BentoCardHeader icon={Sparkles} title="Quick actions" description="Jump back in" />
                <div className="grid grid-cols-2 gap-2">
                  {[
                    { label: 'Find vendors', href: '/vendors', icon: Search },
                    { label: 'AI assistant', href: '/assistant', icon: Bot },
                    { label: 'AI calls', href: '/calls', icon: Phone },
                    { label: 'New RFQ', href: '/rfqs', icon: Plus },
                  ].map((action) => (
                    <Link
                      key={action.label}
                      href={action.href}
                      className="group flex flex-col items-start gap-2 rounded-control border border-border bg-surface-2 p-3 transition-all hover:border-accent/40 hover:bg-surface"
                    >
                      <action.icon size={18} className="text-accent" aria-hidden />
                      <span className="text-[12px] font-medium">{action.label}</span>
                    </Link>
                  ))}
                </div>
              </BentoCard>
            </motion.div>
          </div>
        </div>
      )}
    </div>
  );
}

function KpiTile({
  icon: Icon,
  accent,
  label,
  value,
  sub,
}: {
  icon: React.ElementType;
  accent: 'brand' | 'accent' | 'success' | 'warning';
  label: string;
  value: string;
  sub: string;
}) {
  const tones: Record<string, string> = {
    brand: 'border-brand/30 bg-brand/10 text-brand',
    accent: 'border-accent/30 bg-accent/10 text-accent',
    success: 'border-success/30 bg-success/10 text-success',
    warning: 'border-warning/30 bg-warning/10 text-warning',
  };
  return (
    <BentoCard>
      <div className="flex items-start justify-between">
        <span className={cn('flex h-9 w-9 items-center justify-center rounded-control border', tones[accent])}>
          <Icon size={17} aria-hidden />
        </span>
      </div>
      <p className="vnd-label mt-4">{label}</p>
      <p className="vnd-num mt-1.5 text-[24px] font-semibold leading-tight">{value}</p>
      <p className="mt-1 text-[11px] text-ink-muted">{sub}</p>
    </BentoCard>
  );
}

function SavingsBars({
  series,
  currency,
}: {
  series: Array<{ label: string; saved: number }>;
  currency: string;
}) {
  const max = Math.max(1, ...series.map((s) => s.saved));
  return (
    <div className="flex h-20 items-end gap-1.5">
      {series.map((point) => (
        <div key={point.label} className="flex flex-1 flex-col items-center gap-1">
          <div className="flex w-full flex-1 items-end">
            <div
              className="w-full rounded-t-sm bg-gradient-to-t from-success/40 to-success"
              style={{ height: `${Math.max(4, (point.saved / max) * 100)}%` }}
              title={`${formatMoney(point.saved, currency)}`}
            />
          </div>
          <span className="vnd-num text-[9px] text-ink-muted">{point.label}</span>
        </div>
      ))}
    </div>
  );
}
