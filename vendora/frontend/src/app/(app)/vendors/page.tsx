'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { motion } from 'framer-motion';
import {
  Archive,
  BadgeCheck,
  Building2,
  Mail,
  MessageCircle,
  Pencil,
  Phone,
  Plus,
  Search,
  Star,
  XCircle,
} from 'lucide-react';
import { VendorDrawer } from '@/components/vendors/VendorDrawer';
import { VendorAvatar } from '@/components/ui/VendorAvatar';
import { Skeleton, EmptyState, ErrorBanner } from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api } from '@/lib/api';
import { VENDOR_CATEGORIES } from '@/lib/constants';
import { useSession } from '@/lib/useSession';
import type { Vendor } from '@/types/api';

type SortKey = 'rating' | 'lead-time' | 'name';

const fadeUp = {
  initial: { opacity: 0, y: 10 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.3, ease: [0.32, 0.72, 0, 1] as const },
};

export default function VendorsPage() {
  const { user } = useSession();
  const { toast } = useToast();
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('');
  const [sort, setSort] = useState<SortKey>('rating');
  const [showArchived, setShowArchived] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editing, setEditing] = useState<Vendor | null>(null);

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
    const filtered = vendors.filter((vendor) => {
      if (category && vendor.category !== category) return false;
      if (!term) return true;
      return [vendor.company_name, vendor.contact_name, vendor.city, vendor.gstin]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(term));
    });
    return filtered.sort((a, b) => {
      if (sort === 'rating') return b.rating - a.rating;
      if (sort === 'lead-time') return a.avg_delivery_days - b.avg_delivery_days;
      return a.company_name.localeCompare(b.company_name);
    });
  }, [vendors, search, category, sort]);

  async function archive(vendor: Vendor) {
    try {
      await api.archiveVendor(vendor.id);
      setVendors((current) => current.filter((item) => item.id !== vendor.id));
      toast(`${vendor.company_name} archived`, { variant: 'info' });
    } catch (err) {
      toast('Archive failed', { variant: 'error', description: (err as Error).message });
    }
  }

  return (
    <div>
      <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="vnd-label mb-1.5">Discovery</p>
          <h1 className="vnd-page-title">Vendor discovery</h1>
          <p className="mt-1.5 max-w-xl text-[13px] text-ink-secondary">
            Your supplier bench. Ratings and lead times feed directly into quote scoring.
          </p>
        </div>
        {canManage ? (
          <button
            type="button"
            onClick={() => {
              setEditing(null);
              setDrawerOpen(true);
            }}
            className="vnd-btn-primary"
          >
            <Plus size={15} aria-hidden /> Add vendor
          </button>
        ) : null}
      </div>

      {error ? <ErrorBanner message={error} onRetry={() => void load()} /> : null}

      {/* Toolbar */}
      <div className="vnd-card mb-4 flex flex-wrap items-center gap-2 px-3 py-2.5">
        <div className="relative min-w-[200px] max-w-[320px] flex-1">
          <Search size={14} className="pointer-events-none absolute left-2.5 top-2.5 text-ink-muted" aria-hidden />
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search vendor, contact or GSTIN"
            className="vnd-input h-9 pl-8 text-[13px]"
            aria-label="Search vendors"
          />
        </div>
        <select
          value={category}
          onChange={(event) => setCategory(event.target.value)}
          className="vnd-select h-9 w-auto text-[13px]"
          aria-label="Filter by category"
        >
          <option value="">All categories</option>
          {VENDOR_CATEGORIES.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
        <select
          value={sort}
          onChange={(event) => setSort(event.target.value as SortKey)}
          className="vnd-select h-9 w-auto text-[13px]"
          aria-label="Sort vendors"
        >
          <option value="rating">Top rated</option>
          <option value="lead-time">Fastest lead time</option>
          <option value="name">Name (A–Z)</option>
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

      {/* Vendor cards */}
      {loading ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-[220px] rounded-card" />
          ))}
        </div>
      ) : rows.length ? (
        <motion.div
          className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3"
          initial="hidden"
          animate="visible"
          variants={fadeUp}
        >
          {rows.map((vendor) => (
            <motion.article
              key={vendor.id}
              variants={fadeUp}
              className="group relative flex flex-col rounded-card border border-border bg-surface p-4 transition-all duration-200 hover:-translate-y-0.5 hover:border-brand/40 hover:shadow-lg"
            >
              <div className="flex items-start gap-3">
                <Link href={`/vendors?vendor=${vendor.id}`} aria-label={vendor.company_name}>
                  <VendorAvatar name={vendor.company_name} size={44} />
                </Link>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <Link
                      href={`/vendors?vendor=${vendor.id}`}
                      className="truncate text-[14px] font-semibold leading-tight hover:text-brand"
                    >
                      {vendor.company_name}
                    </Link>
                    {vendor.gstin ? (
                      <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-success/30 bg-success/10 px-1.5 py-0.5 text-[10px] font-medium text-success">
                        <BadgeCheck size={11} aria-hidden /> Verified
                      </span>
                    ) : (
                      <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-border px-1.5 py-0.5 text-[10px] text-ink-muted">
                        <XCircle size={10} aria-hidden /> Unverified
                      </span>
                    )}
                  </div>
                  <p className="mt-0.5 truncate text-[11px] text-ink-muted">
                    {[vendor.contact_name, vendor.city].filter(Boolean).join(' · ') || 'No contact'}
                  </p>
                </div>
              </div>

              <div className="mt-3 flex items-center gap-3 text-[12px]">
                <span className="inline-flex items-center gap-1 font-medium text-warning">
                  <Star size={12} className="fill-warning" aria-hidden />
                  {vendor.rating.toFixed(1)}
                </span>
                {vendor.category ? (
                  <span className="vnd-pill-neutral normal-case">{vendor.category}</span>
                ) : null}
                <span className="ml-auto vnd-num text-ink-muted">{vendor.avg_delivery_days}d lead</span>
              </div>

              <div className="mt-3 flex items-center gap-2">
                {vendor.email ? (
                  <span className="inline-flex h-8 w-8 items-center justify-center rounded-control border border-border text-ink-muted" title={vendor.email}>
                    <Mail size={13} aria-hidden />
                  </span>
                ) : null}
                {vendor.whatsapp_number ? (
                  <span className="inline-flex h-8 w-8 items-center justify-center rounded-control border border-border text-ink-muted" title={vendor.whatsapp_number}>
                    <MessageCircle size={13} aria-hidden />
                  </span>
                ) : null}
                {!vendor.email && !vendor.whatsapp_number ? (
                  <span className="inline-flex items-center gap-1 text-[11px] text-danger">
                    <XCircle size={11} aria-hidden /> Unreachable
                  </span>
                ) : null}
              </div>

              <div className="mt-auto flex items-center gap-2 pt-4">
                <Link href={`/calls?vendor=${vendor.id}`} className="vnd-btn-primary h-9 flex-1 justify-center text-[12px]">
                  <Phone size={13} aria-hidden /> AI call
                </Link>
                <Link
                  href={`/vendors?vendor=${vendor.id}`}
                  className="vnd-btn-secondary h-9 flex-1 justify-center text-[12px]"
                >
                  Profile
                </Link>
                {canManage ? (
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => {
                        setEditing(vendor);
                        setDrawerOpen(true);
                      }}
                      className="rounded-control p-2 text-ink-muted transition-colors hover:bg-surface-2 hover:text-ink"
                      aria-label={`Edit ${vendor.company_name}`}
                    >
                      <Pencil size={13} />
                    </button>
                    <button
                      type="button"
                      onClick={() => void archive(vendor)}
                      className="rounded-control p-2 text-ink-muted transition-colors hover:bg-danger-soft hover:text-danger"
                      aria-label={`Archive ${vendor.company_name}`}
                    >
                      <Archive size={13} />
                    </button>
                  </div>
                ) : null}
              </div>
            </motion.article>
          ))}
        </motion.div>
      ) : (
        <div className="vnd-card">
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
                <button
                  type="button"
                  className="vnd-btn-primary"
                  onClick={() => {
                    setEditing(null);
                    setDrawerOpen(true);
                  }}
                >
                  <Plus size={15} aria-hidden /> Add vendor
                </button>
              ) : (
                <button type="button" className="vnd-btn-secondary" onClick={() => { setSearch(''); setCategory(''); }}>
                  Clear filters
                </button>
              )
            }
          />
        </div>
      )}

      {!loading && !error ? (
        <p className="mt-5 text-[11px] text-ink-muted">
          Ready to buy?{' '}
          <Link href="/rfqs?new=1" className="text-accent hover:underline">
            Create an RFQ
          </Link>{' '}
          and pick these vendors.
        </p>
      ) : null}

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
    </div>
  );
}
