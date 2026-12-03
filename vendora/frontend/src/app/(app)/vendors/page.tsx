'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import type { ColumnDef } from '@tanstack/react-table';
import { Archive, Building2, Mail, MessageCircle, Pencil, Plus, Search, Star } from 'lucide-react';
import { VendorDrawer } from '@/components/vendors/VendorDrawer';
import { DataTable } from '@/components/ui/DataTable';
import { Button, EmptyState, ErrorBanner, PageHeader, TableSkeleton } from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api } from '@/lib/api';
import { VENDOR_CATEGORIES } from '@/lib/constants';
import { cn } from '@/lib/cn';
import { useSession } from '@/lib/useSession';
import type { Vendor } from '@/types/api';

export default function VendorsPage() {
  const { user } = useSession();
  const { toast } = useToast();
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('');
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editing, setEditing] = useState<Vendor | null>(null);
  const [showArchived, setShowArchived] = useState(false);

  const canManage = user ? ['ADMIN', 'BUYER'].includes(user.role) : false;

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listVendors({ limit: 200, include_archived: showArchived });
      setVendors(res.items);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, [showArchived]);

  useEffect(() => {
    void load();
  }, [load]);

  const rows = useMemo(() => {
    const term = search.trim().toLowerCase();
    return vendors.filter((vendor) => {
      if (category && vendor.category !== category) return false;
      if (!term) return true;
      return [vendor.company_name, vendor.contact_name, vendor.city, vendor.gstin]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(term));
    });
  }, [vendors, search, category]);

  async function archive(vendor: Vendor) {
    try {
      await api.archiveVendor(vendor.id);
      setVendors((current) => current.filter((item) => item.id !== vendor.id));
      toast(`${vendor.company_name} archived`, { variant: 'info' });
    } catch (err) {
      toast('Archive failed', { variant: 'error', description: (err as Error).message });
    }
  }

  const columns = useMemo<ColumnDef<Vendor, unknown>[]>(
    () => [
      {
        accessorKey: 'company_name',
        header: 'Vendor',
        cell: ({ row }) => (
          <div className="min-w-[200px]">
            <p className="text-[13px] font-medium text-ink">{row.original.company_name}</p>
            <p className="text-[11px] text-ink-muted">
              {[row.original.contact_name, row.original.city].filter(Boolean).join(' · ') || 'No contact'}
            </p>
          </div>
        ),
      },
      {
        accessorKey: 'category',
        header: 'Category',
        cell: ({ row }) => (
          <span className="vnd-pill-neutral normal-case">{row.original.category ?? '—'}</span>
        ),
      },
      {
        id: 'reach',
        header: 'Reachable',
        cell: ({ row }) => (
          <div className="flex items-center gap-2 text-ink-secondary">
            {row.original.email ? (
              <span title={row.original.email} aria-label={`Email ${row.original.email}`}>
                <Mail size={13} aria-hidden />
              </span>
            ) : null}
            {row.original.whatsapp_number ? (
              <span title={row.original.whatsapp_number} aria-label={`WhatsApp ${row.original.whatsapp_number}`}>
                <MessageCircle size={13} aria-hidden />
              </span>
            ) : null}
            {!row.original.email && !row.original.whatsapp_number ? (
              <span className="text-[11px] text-danger">Unreachable</span>
            ) : null}
          </div>
        ),
      },
      {
        id: 'voice',
        header: 'Voice',
        cell: ({ row }) =>
          row.original.phone_masked && row.original.voice_consent ? (
            <span className="vnd-pill-success normal-case" title={`Callable on ${row.original.phone_masked}`}>
              Callable
            </span>
          ) : (
            <span
              className="vnd-pill-neutral normal-case"
              title={row.original.phone_masked ? 'No voice-call consent on file' : 'No phone number on file'}
            >
              {row.original.phone_masked ? 'No consent' : 'No number'}
            </span>
          ),
      },
      {
        accessorKey: 'gstin',
        header: 'GSTIN',
        cell: ({ row }) => (
          <span className="vnd-num text-[12px]">{row.original.gstin ?? '—'}</span>
        ),
      },
      {
        accessorKey: 'rating',
        header: 'Rating',
        meta: { align: 'right' },
        cell: ({ row }) => (
          <span className="inline-flex items-center gap-1">
            <Star
              size={11}
              className={cn(row.original.rating >= 4 ? 'fill-warning text-warning' : 'text-ink-muted')}
              aria-hidden
            />
            <span className="vnd-num text-[12px]">{row.original.rating.toFixed(1)}</span>
          </span>
        ),
      },
      {
        accessorKey: 'avg_delivery_days',
        header: 'Avg lead time',
        meta: { align: 'right' },
        cell: ({ row }) => <span className="vnd-num text-[12px]">{row.original.avg_delivery_days}d</span>,
      },
      {
        id: 'actions',
        header: '',
        cell: ({ row }) =>
          canManage ? (
            <div className="flex items-center justify-end gap-1">
              <button
                type="button"
                onClick={(event) => {
                  event.stopPropagation();
                  setEditing(row.original);
                  setDrawerOpen(true);
                }}
                className="rounded p-1.5 text-ink-muted hover:bg-canvas hover:text-ink"
                aria-label={`Edit ${row.original.company_name}`}
              >
                <Pencil size={13} />
              </button>
              <button
                type="button"
                onClick={(event) => {
                  event.stopPropagation();
                  void archive(row.original);
                }}
                className="rounded p-1.5 text-ink-muted hover:bg-danger-soft hover:text-danger"
                aria-label={`Archive ${row.original.company_name}`}
              >
                <Archive size={13} />
              </button>
            </div>
          ) : null,
      },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [canManage],
  );

  return (
    <>
      <PageHeader
        title="Vendors"
        description="Your supplier bench. Ratings and lead times feed directly into quote scoring."
        actions={
          canManage ? (
            <Button
              icon={Plus}
              onClick={() => {
                setEditing(null);
                setDrawerOpen(true);
              }}
            >
              Add vendor
            </Button>
          ) : null
        }
      />

      {error ? <ErrorBanner message={error} onRetry={() => void load()} /> : null}

      <div className="vnd-card">
        <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-3">
          <div className="relative flex-1 min-w-[200px] max-w-[320px]">
            <Search size={14} className="pointer-events-none absolute left-2.5 top-2.5 text-ink-muted" aria-hidden />
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search vendor, contact or GSTIN"
              className="vnd-input h-8 pl-8 text-[13px]"
              aria-label="Search vendors"
            />
          </div>
          <select
            value={category}
            onChange={(event) => setCategory(event.target.value)}
            className="vnd-select h-8 w-auto text-[13px]"
            aria-label="Filter by category"
          >
            <option value="">All categories</option>
            {VENDOR_CATEGORIES.map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>
          <label className="ml-auto flex items-center gap-1.5 text-[11px] text-ink-secondary">
            <input
              type="checkbox"
              checked={showArchived}
              onChange={(event) => setShowArchived(event.target.checked)}
              className="h-3.5 w-3.5 rounded border-border accent-ink"
            />
            Archived
          </label>
          <span className="vnd-num text-[11px] text-ink-muted">{rows.length} vendors</span>
        </div>

        {loading ? (
          <TableSkeleton rows={6} columns={6} />
        ) : (
          <DataTable
            data={rows}
            columns={columns}
            rowKey={(row) => row.id}
            initialSorting={[{ id: 'rating', desc: true }]}
            emptyState={
              <div className="p-5">
                <EmptyState
                  icon={Building2}
                  title={vendors.length === 0 ? 'No vendors yet' : 'No vendors match'}
                  description={
                    vendors.length === 0
                      ? 'Add the suppliers you regularly buy from — Vendora will route RFQs to them automatically.'
                      : 'Try a different search term or category.'
                  }
                  action={
                    vendors.length === 0 && canManage ? (
                      <Button
                        icon={Plus}
                        onClick={() => {
                          setEditing(null);
                          setDrawerOpen(true);
                        }}
                      >
                        Add vendor
                      </Button>
                    ) : (
                      <Button
                        variant="secondary"
                        onClick={() => {
                          setSearch('');
                          setCategory('');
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
        Ready to buy?{' '}
        <Link href="/rfqs?new=1" className="text-accent hover:underline">
          Create an RFQ
        </Link>{' '}
        and pick these vendors.
      </p>

      <VendorDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        vendor={editing}
        onSaved={(saved) =>
          setVendors((current) => {
            const exists = current.some((item) => item.id === saved.id);
            return exists ? current.map((item) => (item.id === saved.id ? saved : item)) : [saved, ...current];
          })
        }
      />
    </>
  );
}
