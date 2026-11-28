'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import {
  ArrowUpRight,
  Building2,
  CheckCircle2,
  FileText,
  Plus,
  ShoppingCart,
  Sparkles,
  TrendingDown,
  Wallet,
} from 'lucide-react';
import { KpiCard } from '@/components/dashboard/KpiCard';
import { SavingsChart } from '@/components/dashboard/SavingsChart';
import {
  Button,
  CardSkeleton,
  EmptyState,
  ErrorBanner,
  PageHeader,
  SectionCard,
  TableSkeleton,
} from '@/components/ui/primitives';
import { api } from '@/lib/api';
import { RFQ_STATUS_LABELS, RFQ_STATUS_STYLES, PO_STATUS_STYLES } from '@/lib/constants';
import { daysUntil, formatDate, formatMoney, formatPercent, relativeTime } from '@/lib/format';
import { cn } from '@/lib/cn';
import { useCapabilities } from '@/lib/useCapabilities';
import { useSession } from '@/lib/useSession';
import type { DashboardSummary } from '@/types/api';

export default function DashboardPage() {
  const { user, org } = useSession();
  const { devSimulator } = useCapabilities();
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.dashboard());
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const currency = data?.currency ?? org?.currency ?? 'INR';
  const firstName = user?.full_name.split(' ')[0] ?? 'there';

  return (
    <>
      <PageHeader
        eyebrow={formatDate(new Date().toISOString())}
        title={`Good to see you, ${firstName}`}
        description="Live view of your RFQ pipeline, quote coverage and realised savings."
        actions={
          <>
            <Link href="/vendors" className="vnd-btn-secondary">
              <Building2 size={15} aria-hidden />
              Vendors
            </Link>
            <Link href="/rfqs?new=1" className="vnd-btn-primary">
              <Plus size={15} aria-hidden />
              New RFQ
            </Link>
          </>
        }
      />

      {error ? <ErrorBanner message={error} onRetry={() => void load()} /> : null}

      {loading && !data ? (
        <CardSkeleton />
      ) : data ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <KpiCard
            label="Active RFQs"
            value={String(data.active_rfqs)}
            icon={FileText}
            hint={`${data.status_breakdown?.UNDER_REVIEW ?? 0} awaiting review`}
          />
          <KpiCard
            label="Quotes received"
            value={String(data.quotes_received)}
            icon={Sparkles}
            tone="accent"
            hint={`avg confidence ${formatPercent(data.avg_quote_confidence * 100, 0)}`}
          />
          <KpiCard
            label="Awaiting approval"
            value={String(data.pending_approvals)}
            icon={CheckCircle2}
            tone={data.pending_approvals > 0 ? 'warning' : 'success'}
            hint={data.pending_approvals > 0 ? 'Action needed' : 'All clear'}
          />
          <KpiCard
            label="PO value awarded"
            value={formatMoney(data.total_po_value, currency, { compact: true })}
            icon={Wallet}
            hint={`${data.approved_po_count} issued POs`}
          />
        </div>
      ) : null}

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        {loading && !data ? (
          <>
            <div className="vnd-card h-56 lg:col-span-2" />
            <div className="vnd-card h-56" />
          </>
        ) : data ? (
          <>
            <SectionCard
              title="Savings trend"
              description="Difference between the highest and winning landed cost per closed RFQ."
              className="lg:col-span-2"
              action={
                <span className="vnd-pill-success">
                  <TrendingDown size={11} aria-hidden />
                  {formatPercent(data.avg_savings_percent)} avg
                </span>
              }
            >
              <SavingsChart data={data.savings_series} currency={currency} />
              <dl className="mt-5 grid grid-cols-3 gap-3 border-t border-border pt-4">
                <div>
                  <dt className="vnd-label">Savings booked</dt>
                  <dd className="vnd-num mt-1 text-[15px] font-semibold text-success">
                    {formatMoney(data.savings_amount, currency, { compact: true })}
                  </dd>
                </div>
                <div>
                  <dt className="vnd-label">Vendors</dt>
                  <dd className="vnd-num mt-1 text-[15px] font-semibold">{data.vendors_count}</dd>
                </div>
                <div>
                  <dt className="vnd-label">Avg savings</dt>
                  <dd className="vnd-num mt-1 text-[15px] font-semibold text-success">
                    {formatPercent(data.avg_savings_percent)}
                  </dd>
                </div>
              </dl>
            </SectionCard>

            <SectionCard title="Pipeline" description="RFQs by current stage.">
              <ul className="space-y-2.5">
                {Object.entries(data.status_breakdown).length === 0 ? (
                  <li className="text-[13px] text-ink-muted">No RFQs yet.</li>
                ) : (
                  Object.entries(data.status_breakdown)
                    .sort((a, b) => b[1] - a[1])
                    .map(([status, count]) => {
                      const total = Object.values(data.status_breakdown).reduce((sum, n) => sum + n, 0);
                      const width = total > 0 ? Math.max(4, (count / total) * 100) : 0;
                      return (
                        <li key={status}>
                          <div className="mb-1 flex items-center justify-between gap-2">
                            <span className={cn(RFQ_STATUS_STYLES[status as keyof typeof RFQ_STATUS_STYLES], 'normal-case')}>
                              {RFQ_STATUS_LABELS[status as keyof typeof RFQ_STATUS_LABELS] ?? status}
                            </span>
                            <span className="vnd-num text-[12px] text-ink-secondary">{count}</span>
                          </div>
                          <div className="h-1.5 overflow-hidden rounded-full bg-canvas">
                            <div className="h-full rounded-full bg-ink/70" style={{ width: `${width}%` }} />
                          </div>
                        </li>
                      );
                    })
                )}
              </ul>
            </SectionCard>
          </>
        ) : null}
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-5">
        <div className="lg:col-span-3">
          <SectionCard
            title="Recent RFQs"
            description="Newest first"
            action={
              <Link href="/rfqs" className="text-[12px] font-medium text-accent hover:underline">
                View all
              </Link>
            }
            bodyClassName=""
          >
            {loading && !data ? (
              <TableSkeleton rows={4} columns={4} />
            ) : data && data.recent_rfqs.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="vnd-table">
                  <thead>
                    <tr>
                      <th>RFQ</th>
                      <th>Status</th>
                      <th className="num">Best landed</th>
                      <th>Deadline</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.recent_rfqs.map((rfq) => {
                      const days = daysUntil(rfq.deadline);
                      return (
                        <tr key={rfq.id} className="cursor-pointer">
                          <td>
                            <Link href={`/rfqs/${rfq.id}`} className="block">
                              <span className="block text-[13px] font-medium text-ink">{rfq.title}</span>
                              <span className="vnd-num text-[11px] text-ink-muted">{rfq.rfq_code}</span>
                            </Link>
                          </td>
                          <td>
                            <span className={RFQ_STATUS_STYLES[rfq.status]}>
                              {RFQ_STATUS_LABELS[rfq.status]}
                            </span>
                          </td>
                          <td className="num">
                            {rfq.lowest_landed_cost !== null
                              ? formatMoney(rfq.lowest_landed_cost, rfq.target_currency, { decimals: 2 })
                              : '—'}
                          </td>
                          <td>
                            <span className="text-[12px]">{formatDate(rfq.deadline)}</span>
                            {days !== null ? (
                              <span
                                className={cn(
                                  'vnd-num ml-1.5 text-[11px]',
                                  days < 0 ? 'text-danger' : days <= 3 ? 'text-warning' : 'text-ink-muted',
                                )}
                              >
                                {days < 0 ? `${Math.abs(days)}d late` : `${days}d`}
                              </span>
                            ) : null}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="p-5">
                <EmptyState
                  icon={FileText}
                  title="No RFQs yet"
                  description="Create your first RFQ and Vendora will dispatch it to your vendors instantly."
                  action={
                    <Link href="/rfqs?new=1" className="vnd-btn-primary">
                      <Plus size={15} aria-hidden />
                      Create RFQ
                    </Link>
                  }
                />
              </div>
            )}
          </SectionCard>
        </div>

        <div className="lg:col-span-2">
          <SectionCard
            title="Approval queue"
            description="Purchase orders above your limit."
            action={
              <Link href="/purchase-orders" className="text-[12px] font-medium text-accent hover:underline">
                Open
              </Link>
            }
            bodyClassName=""
          >
            {data && data.pending_approval_items.length > 0 ? (
              <ul className="divide-y divide-border">
                {data.pending_approval_items.map((item) => (
                  <li key={item.po_id}>
                    <Link
                      href={`/purchase-orders/${item.po_id}`}
                      className="group flex items-center justify-between gap-3 px-5 py-3 hover:bg-canvas"
                    >
                      <div className="min-w-0">
                        <p className="vnd-num truncate text-[12px] font-medium text-ink">{item.po_number}</p>
                        <p className="truncate text-[11px] text-ink-secondary">
                          {item.vendor_name} · {relativeTime(item.created_at)}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="vnd-num text-[13px] font-medium text-ink">
                          {formatMoney(item.total_amount, currency)}
                        </span>
                        <ArrowUpRight
                          size={14}
                          className="text-ink-muted transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5"
                          aria-hidden
                        />
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="p-5">
                <EmptyState
                  icon={ShoppingCart}
                  title="Nothing to approve"
                  description="Purchase orders that exceed your approval limit will land here."
                  action={
                    <span className={PO_STATUS_STYLES.ISSUED}>
                      <CheckCircle2 size={11} aria-hidden /> Queue clear
                    </span>
                  }
                />
              </div>
            )}
          </SectionCard>
        </div>
      </div>

      {devSimulator && data && data.quotes_received === 0 && data.active_rfqs > 0 ? (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-card border border-accent/20 bg-accent-soft p-4">
          <div className="flex items-start gap-2.5">
            <Sparkles size={16} className="mt-0.5 text-accent" aria-hidden />
            <div>
              <p className="text-[13px] font-medium text-ink">Waiting on vendor replies?</p>
              <p className="text-[12px] text-ink-secondary">
                Use the dev simulator on any RFQ to run a realistic reply end to end.
              </p>
            </div>
          </div>
          <Link href="/rfqs" className="vnd-btn-secondary">
            Open an RFQ
          </Link>
        </div>
      ) : null}
    </>
  );
}
