'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import type { ColumnDef } from '@tanstack/react-table';
import { Download, Search, ShoppingCart } from 'lucide-react';
import { DataTable } from '@/components/ui/DataTable';
import {
  Button,
  EmptyState,
  ErrorBanner,
  KpiHeader,
  PageHeader,
  StatusPill,
  TableSkeleton,
  Tabs,
} from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api } from '@/lib/api';
import { PO_STATUS_LABELS } from '@/lib/constants';
import { formatDate, formatMoney, relativeTime } from '@/lib/format';
import { cn } from '@/lib/cn';
import { useSession } from '@/lib/useSession';
import type { PoStatus, PurchaseOrder } from '@/types/api';

const TONE: Record<PoStatus, 'warning' | 'success' | 'danger' | 'neutral'> = {
  PENDING_APPROVAL: 'warning',
  APPROVED: 'success',
  ISSUED: 'success',
  CANCELLED: 'danger',
};

const TABS: Array<{ value: PoStatus | 'ALL'; label: string }> = [
  { value: 'ALL', label: 'All' },
  { value: 'PENDING_APPROVAL', label: 'Pending approval' },
  { value: 'ISSUED', label: 'Issued' },
  { value: 'CANCELLED', label: 'Cancelled' },
];

export default function PurchaseOrdersPage() {
  const router = useRouter();
  const { toast } = useToast();
  const { org } = useSession();
  const [items, setItems] = useState<PurchaseOrder[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<PoStatus | 'ALL'>('ALL');
  const [search, setSearch] = useState('');
  const [exporting, setExporting] = useState(false);
  const currency = org?.currency ?? 'INR';

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listPurchaseOrders({ limit: 100 });
      setItems(res.items);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const rows = useMemo(() => {
    const term = search.trim().toLowerCase();
    return items.filter((po) => {
      if (status !== 'ALL' && po.status !== status) return false;
      if (!term) return true;
      return [po.po_number, po.vendor_name, po.rfq_code, po.rfq_title]
        .filter(Boolean)
        .some((value) => value.toLowerCase().includes(term));
    });
  }, [items, status, search]);

  const totals = useMemo(() => {
    const issued = items.filter((po) => po.status === 'ISSUED' || po.status === 'APPROVED');
    return {
      value: issued.reduce((sum, po) => sum + po.total_amount, 0),
      issued: issued.length,
      pending: items.filter((po) => po.status === 'PENDING_APPROVAL').length,
    };
  }, [items]);

  async function exportAll() {
    setExporting(true);
    try {
      const blob = await api.exportPurchaseOrders('xlsx');
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = 'vendora-purchase-orders.xlsx';
      anchor.click();
      URL.revokeObjectURL(url);
      toast('Purchase orders exported', { variant: 'success' });
    } catch (err) {
      toast('Export failed', { variant: 'error', description: (err as Error).message });
    } finally {
      setExporting(false);
    }
  }

  const columns = useMemo<ColumnDef<PurchaseOrder, unknown>[]>(
    () => [
      {
        accessorKey: 'po_number',
        header: 'PO',
        cell: ({ row }) => (
          <div className="min-w-[180px]">
            <p className="vnd-num text-[13px] font-medium text-ink">{row.original.po_number}</p>
            <p className="truncate text-[11px] text-ink-muted">{row.original.rfq_title}</p>
          </div>
        ),
      },
      {
        accessorKey: 'vendor_name',
        header: 'Vendor',
        cell: ({ row }) => <span className="text-[13px]">{row.original.vendor_name}</span>,
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusPill label={PO_STATUS_LABELS[row.original.status]} tone={TONE[row.original.status]} />,
      },
      {
        accessorKey: 'total_amount',
        header: 'Amount',
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span
            className={cn(
              'vnd-num font-medium',
              org && row.original.total_amount > org.approval_threshold_amount ? 'text-warning' : 'text-ink',
            )}
            title={
              org && row.original.total_amount > org.approval_threshold_amount ? 'Above approval limit' : undefined
            }
          >
            {formatMoney(row.original.total_amount, currency, { decimals: 2 })}
          </span>
        ),
      },
      {
        accessorKey: 'approved_by_name',
        header: 'Approved by',
        cell: ({ row }) => (
          <span className="text-[12px]">{row.original.approved_by_name ?? '—'}</span>
        ),
      },
      {
        accessorKey: 'created_at',
        header: 'Created',
        meta: { align: 'right' },
        cell: ({ row }) => (
          <div>
            <p className="text-[12px]">{formatDate(row.original.created_at)}</p>
            <p className="text-[11px] text-ink-muted">{relativeTime(row.original.created_at)}</p>
          </div>
        ),
      },
    ],
    [currency, org],
  );

  return (
    <>
      <PageHeader
        title="Purchase orders"
        description="Approved spend, with the audit trail and the GST-compliant PO document."
        actions={
          <Button variant="secondary" icon={Download} loading={exporting} onClick={() => void exportAll()}>
            Export
          </Button>
        }
      />

      {error ? <ErrorBanner message={error} onRetry={() => void load()} /> : null}

      <KpiHeader
        items={[
          { label: 'Awarded value', value: formatMoney(totals.value, currency, { compact: true }) },
          { label: 'Issued POs', value: String(totals.issued) },
          {
            label: 'Pending approval',
            value: String(totals.pending),
            tone: totals.pending > 0 ? 'warning' : 'success',
          },
          { label: 'Total POs', value: String(items.length) },
        ]}
      />

      <div className="mt-4 vnd-card">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 pt-1">
          <Tabs tabs={TABS} value={status} onChange={setStatus} />
          <div className="relative mb-2 w-full max-w-[260px]">
            <Search size={14} className="pointer-events-none absolute left-2.5 top-2.5 text-ink-muted" aria-hidden />
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search PO, vendor or RFQ"
              className="vnd-input h-8 pl-8 text-[13px]"
              aria-label="Search purchase orders"
            />
          </div>
        </div>

        {loading ? (
          <TableSkeleton rows={5} columns={6} />
        ) : (
          <DataTable
            data={rows}
            columns={columns}
            rowKey={(row) => row.id}
            onRowClick={(row) => router.push(`/purchase-orders/${row.id}`)}
            initialSorting={[{ id: 'created_at', desc: true }]}
            emptyState={
              <div className="p-5">
                <EmptyState
                  icon={ShoppingCart}
                  title={items.length === 0 ? 'No purchase orders yet' : 'No matching POs'}
                  description={
                    items.length === 0
                      ? 'Award an RFQ to a vendor and the purchase order will appear here for approval.'
                      : 'Adjust the status tab or clear the search.'
                  }
                  action={
                    items.length === 0 ? (
                      <Link href="/rfqs" className="vnd-btn-primary">
                        Go to RFQs
                      </Link>
                    ) : (
                      <Button
                        variant="secondary"
                        onClick={() => {
                          setStatus('ALL');
                          setSearch('');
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
    </>
  );
}
