'use client';

import { Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import type { ColumnDef } from '@tanstack/react-table';
import { Download, FileText, Plus, Search } from 'lucide-react';
import { CreateRfqDrawer } from '@/components/rfq/CreateRfqDrawer';
import { DataTable } from '@/components/ui/DataTable';
import {
  Button,
  EmptyState,
  ErrorBanner,
  PageHeader,
  StatusPill,
  TableSkeleton,
  Tabs,
} from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api } from '@/lib/api';
import { RFQ_STATUS_LABELS } from '@/lib/constants';
import { daysUntil, formatDate, formatMoney, formatNumber } from '@/lib/format';
import { cn } from '@/lib/cn';
import type { Rfq, RfqStatus } from '@/types/api';

const STATUS_TABS: Array<{ value: RfqStatus | 'ALL'; label: string }> = [
  { value: 'ALL', label: 'All' },
  { value: 'COLLECTING_QUOTES', label: 'Collecting' },
  { value: 'UNDER_REVIEW', label: 'Review' },
  { value: 'NEGOTIATING', label: 'Negotiating' },
  { value: 'PO_ISSUED', label: 'PO issued' },
  { value: 'CANCELLED', label: 'Cancelled' },
];

const TONE: Record<RfqStatus, 'neutral' | 'accent' | 'success' | 'warning' | 'danger'> = {
  DRAFT: 'neutral',
  DISPATCHED: 'accent',
  COLLECTING_QUOTES: 'accent',
  UNDER_REVIEW: 'warning',
  NEGOTIATING: 'warning',
  APPROVED: 'success',
  PO_ISSUED: 'success',
  CLOSED: 'neutral',
  CANCELLED: 'danger',
};

function RfqList() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { toast } = useToast();
  const [items, setItems] = useState<Rfq[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<RfqStatus | 'ALL'>('ALL');
  const [search, setSearch] = useState('');
  const [drawerOpen, setDrawerOpen] = useState(searchParams.get('new') === '1');

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listRfqs({ limit: 100, status: status === 'ALL' ? undefined : status });
      setItems(res.items);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, [status]);

  useEffect(() => {
    void load();
  }, [load]);

  const rows = useMemo(() => {
    const term = search.trim().toLowerCase();
    if (!term) return items;
    return items.filter((rfq) =>
      [rfq.title, rfq.rfq_code, rfq.item_name]
        .filter(Boolean)
        .some((value) => value.toLowerCase().includes(term)),
    );
  }, [items, search]);

  const columns = useMemo<ColumnDef<Rfq, unknown>[]>(
    () => [
      {
        accessorKey: 'title',
        header: 'RFQ',
        cell: ({ row }) => (
          <div className="min-w-[220px]">
            <p className="text-[13px] font-medium text-ink">{row.original.title}</p>
            <p className="vnd-num text-[11px] text-ink-muted">{row.original.rfq_code}</p>
          </div>
        ),
      },
      {
        accessorKey: 'item_name',
        header: 'Item',
        cell: ({ row }) => (
          <div className="whitespace-nowrap">
            <p className="text-[12px]">{row.original.item_name}</p>
            <p className="vnd-num text-[11px] text-ink-muted">
              {formatNumber(row.original.quantity, 0)} {row.original.unit}
            </p>
          </div>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusPill label={RFQ_STATUS_LABELS[row.original.status]} tone={TONE[row.original.status]} />,
      },
      {
        accessorKey: 'vendor_count',
        header: 'Vendors',
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="vnd-num">
            {row.original.quote_count}/{row.original.vendor_count}
          </span>
        ),
      },
      {
        accessorKey: 'lowest_landed_cost',
        header: 'Best landed',
        meta: { align: 'right' },
        cell: ({ row }) =>
          row.original.lowest_landed_cost !== null ? (
            <span className="vnd-num font-medium text-ink">
              {formatMoney(row.original.lowest_landed_cost, row.original.target_currency, { decimals: 2 })}
            </span>
          ) : (
            <span className="text-ink-muted">—</span>
          ),
      },
      {
        accessorKey: 'deadline',
        header: 'Deadline',
        meta: { align: 'right' },
        cell: ({ row }) => {
          const days = daysUntil(row.original.deadline);
          const isOpen = !['PO_ISSUED', 'CANCELLED', 'CLOSED'].includes(row.original.status);
          return (
            <div>
              <p className="vnd-num text-[12px]">{formatDate(row.original.deadline)}</p>
              {isOpen && days !== null ? (
                <p
                  className={cn(
                    'vnd-num text-[11px]',
                    days < 0 ? 'text-danger' : days <= 3 ? 'text-warning' : 'text-ink-muted',
                  )}
                >
                  {days < 0 ? `${Math.abs(days)}d overdue` : `${days}d left`}
                </p>
              ) : null}
            </div>
          );
        },
      },
    ],
    [],
  );

  async function exportTable() {
    if (status === 'ALL' && rows.length > 0) {
      toast('Open an RFQ to export its comparison matrix', { variant: 'info' });
      return;
    }
    toast('Pick a status tab, then export from an RFQ', { variant: 'info' });
  }

  return (
    <>
      <PageHeader
        title="RFQs"
        description="Every requirement, from dispatch to purchase order, in one audited trail."
        actions={
          <>
            <Button variant="secondary" icon={Download} onClick={() => void exportTable()}>
              Export
            </Button>
            <Button icon={Plus} onClick={() => setDrawerOpen(true)}>
              New RFQ
            </Button>
          </>
        }
      />

      {error ? <ErrorBanner message={error} onRetry={() => void load()} /> : null}

      <div className="vnd-card">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 pt-1">
          <Tabs tabs={STATUS_TABS} value={status} onChange={(value) => setStatus(value)} />
          <div className="relative mb-2 w-full max-w-[260px]">
            <Search size={14} className="pointer-events-none absolute left-2.5 top-2.5 text-ink-muted" aria-hidden />
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search RFQ or item"
              className="vnd-input h-8 pl-8 text-[13px]"
              aria-label="Search RFQs"
            />
          </div>
        </div>

        {loading ? (
          <TableSkeleton rows={6} columns={6} />
        ) : (
          <DataTable
            data={rows}
            columns={columns}
            rowKey={(row) => row.id}
            onRowClick={(row) => router.push(`/rfqs/${row.id}`)}
            initialSorting={[{ id: 'deadline', desc: false }]}
            emptyState={
              <div className="p-5">
                <EmptyState
                  icon={FileText}
                  title={items.length === 0 ? 'No RFQs yet' : 'No matching RFQs'}
                  description={
                    items.length === 0
                      ? 'Create an RFQ and Vendora will dispatch it to your chosen vendors over email and WhatsApp.'
                      : 'Try a different status tab or clear the search.'
                  }
                  action={
                    items.length === 0 ? (
                      <Button icon={Plus} onClick={() => setDrawerOpen(true)}>
                        Create RFQ
                      </Button>
                    ) : (
                      <Button
                        variant="secondary"
                        onClick={() => {
                          setSearch('');
                          setStatus('ALL');
                        }}
                      >
                        Clear filters
                      </Button>
                    )
                  }
                />
              </div>
            }
          />
        )}
      </div>

      <p className="mt-3 text-[11px] text-ink-muted">
        Need the comparison matrix?{' '}
        <Link href="/rfqs" className="text-accent hover:underline">
          Open an RFQ
        </Link>{' '}
        to download CSV or Excel.
      </p>

      <CreateRfqDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        onCreated={(rfq) => {
          setItems((current) => [rfq, ...current]);
          router.push(`/rfqs/${rfq.id}`);
        }}
      />
    </>
  );
}

export default function RfqsPage() {
  return (
    <Suspense fallback={<TableSkeleton rows={6} columns={6} />}>
      <RfqList />
    </Suspense>
  );
}
