'use client';

import * as React from 'react';
import Link from 'next/link';
import { use, useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { motion } from 'framer-motion';
import {
  ArrowLeft,
  BadgeCheck,
  Building2,
  FileSpreadsheet,
  Mail,
  MessageCircle,
  MapPin,
  Phone,
  Star,
  Users,
  XCircle,
  Zap,
} from 'lucide-react';
import { BentoCard, BentoCardHeader } from '@/components/ui/BentoCard';
import { VendorAvatar } from '@/components/ui/VendorAvatar';
import { Skeleton, EmptyState, ErrorBanner } from '@/components/ui/primitives';
import { api } from '@/lib/api';
import { RFQ_STATUS_STYLES } from '@/lib/constants';
import { cn } from '@/lib/cn';
import { formatMoney, formatNumber, relativeTime } from '@/lib/format';
import type { Rfq, Vendor } from '@/types/api';

const fadeUp = {
  initial: { opacity: 0, y: 10 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.35, ease: [0.32, 0.72, 0, 1] as const },
};

export default function VendorProfilePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const [vendor, setVendor] = useState<Vendor | null>(null);
  const [rfqs, setRfqs] = useState<Rfq[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [vendorRes, rfqRes] = await Promise.all([
        api.getVendor(id),
        api.listRfqs({ vendor_id: id, limit: 20 }),
      ]);
      setVendor(vendorRes);
      setRfqs(rfqRes.items);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-40" />
        <div className="vnd-card h-40" />
        <div className="grid gap-4 sm:grid-cols-2">
          <Skeleton className="h-64 rounded-card" />
          <Skeleton className="h-64 rounded-card" />
        </div>
      </div>
    );
  }

  if (error || !vendor) {
    return (
      <div>
        <ErrorBanner message={error ?? 'Vendor not found'} onRetry={() => void load()} />
        <Link href="/vendors" className="vnd-btn-secondary">
          <ArrowLeft size={15} aria-hidden /> Back to vendors
        </Link>
      </div>
    );
  }

  const verified = Boolean(vendor.gstin);

  return (
    <div>
      <Link
        href="/vendors"
        className="mb-3 inline-flex items-center gap-1 text-[12px] font-medium text-ink-secondary hover:text-ink"
      >
        <ArrowLeft size={13} aria-hidden /> All vendors
      </Link>

      {/* ---- Header ---- */}
      <motion.div {...fadeUp} className="mb-5">
        <div className="vnd-glass-strong rounded-card p-5">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="flex items-start gap-4">
              <VendorAvatar name={vendor.company_name} size={56} />
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h1 className="vnd-page-title">{vendor.company_name}</h1>
                  {verified ? (
                    <span className="inline-flex items-center gap-1 rounded-full border border-success/30 bg-success/10 px-2 py-0.5 text-[10px] font-medium text-success">
                      <BadgeCheck size={11} aria-hidden /> GST verified
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded-full border border-border px-2 py-0.5 text-[10px] text-ink-muted">
                      <XCircle size={10} aria-hidden /> Unverified
                    </span>
                  )}
                </div>
                <p className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-ink-secondary">
                  {vendor.category ? <span className="inline-flex items-center gap-1"><Building2 size={12} aria-hidden /> {vendor.category}</span> : null}
                  {vendor.city ? <span className="inline-flex items-center gap-1"><MapPin size={12} aria-hidden /> {vendor.city}</span> : null}
                  <span className="inline-flex items-center gap-1">
                    <Star size={12} className="fill-warning text-warning" aria-hidden />
                    {vendor.rating.toFixed(1)} rating
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <Zap size={12} aria-hidden /> {vendor.avg_delivery_days}d avg lead
                  </span>
                </p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => router.push(`/calls?vendor=${vendor.id}`)}
                className="vnd-btn-primary"
              >
                <Phone size={15} aria-hidden /> AI call
              </button>
              <Link href={`/rfqs?new=1`} className="vnd-btn-secondary">
                Start RFQ
              </Link>
            </div>
          </div>

          {/* Contact strip */}
          <div className="mt-4 flex flex-wrap gap-3 border-t border-border pt-4">
            {vendor.contact_name ? (
              <div className="flex items-center gap-2 text-[12px]">
                <Users size={13} className="text-ink-muted" aria-hidden />
                <span className="text-ink-secondary">Contact:</span>
                <span className="font-medium">{vendor.contact_name}</span>
              </div>
            ) : null}
            {vendor.email ? (
              <a
                href={`mailto:${vendor.email}`}
                className="inline-flex items-center gap-1.5 text-[12px] text-accent hover:underline"
              >
                <Mail size={13} aria-hidden /> {vendor.email}
              </a>
            ) : null}
            {vendor.whatsapp_number ? (
              <a
                href={`https://wa.me/${vendor.whatsapp_number.replace(/[^\d]/g, '')}`}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 text-[12px] text-accent hover:underline"
              >
                <MessageCircle size={13} aria-hidden /> {vendor.whatsapp_number}
              </a>
            ) : null}
            {vendor.gstin ? (
              <span className="vnd-num ml-auto text-[11px] text-ink-muted">GSTIN {vendor.gstin}</span>
            ) : null}
          </div>
        </div>
      </motion.div>

      <div className="grid gap-4 lg:grid-cols-3">
        {/* ---- Business info ---- */}
        <motion.div {...fadeUp} className="lg:col-span-2">
          <BentoCard accent="brand">
            <BentoCardHeader icon={Building2} title="Business information" description="Vendor profile details" />
            <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
              <InfoRow label="Company" value={vendor.company_name} />
              <InfoRow label="Category" value={vendor.category ?? '—'} />
              <InfoRow label="Location" value={vendor.city ?? '—'} />
              <InfoRow label="Contact person" value={vendor.contact_name ?? '—'} />
              <InfoRow label="Email" value={vendor.email ?? '—'} />
              <InfoRow label="WhatsApp" value={vendor.whatsapp_number ?? '—'} />
              <InfoRow label="GSTIN" value={vendor.gstin ?? '—'} />
              <InfoRow label="Joined" value={relativeTime(vendor.created_at)} />
            </dl>
          </BentoCard>

          {/* ---- Previous quotations ---- */}
          <motion.div {...fadeUp} className="mt-4">
            <BentoCard accent="success">
              <BentoCardHeader
                icon={FileSpreadsheet}
                title="Previous quotations"
                description={`${rfqs.length} RFQs involving this vendor`}
              />
              {rfqs.length ? (
                <ul className="divide-y divide-border">
                  {rfqs.map((rfq) => (
                    <li key={rfq.id}>
                      <Link
                        href={`/rfqs/${rfq.id}`}
                        className="flex items-center gap-3 py-3 transition-colors hover:bg-surface-2"
                      >
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-[13px] font-medium">{rfq.title}</p>
                          <p className="vnd-num text-[11px] text-ink-muted">
                            {rfq.rfq_code} · {formatNumber(rfq.quantity, 0)} {rfq.unit} · {relativeTime(rfq.created_at)}
                          </p>
                        </div>
                        {rfq.lowest_landed_cost != null ? (
                          <span className="vnd-num hidden text-[12px] font-medium text-success sm:block">
                            {formatMoney(rfq.lowest_landed_cost, rfq.target_currency)}
                          </span>
                        ) : null}
                        <span className={cn('vnd-pill', RFQ_STATUS_STYLES[rfq.status] ?? 'vnd-pill-neutral')}>
                          {rfq.status}
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState
                  icon={Building2}
                  title="No quotations yet"
                  description="RFQs dispatched to this vendor will appear here."
                />
              )}
            </BentoCard>
          </motion.div>
        </motion.div>

        {/* ---- Right rail ---- */}
        <div className="space-y-4">
          <motion.div {...fadeUp}>
            <BentoCard accent="accent">
              <BentoCardHeader icon={Star} title="Performance" description="Sourcing signals" />
              <div className="grid grid-cols-2 gap-3">
                <Stat label="Rating" value={`${vendor.rating.toFixed(1)}`} icon={Star} tone="warning" />
                <Stat label="Avg lead time" value={`${vendor.avg_delivery_days}d`} icon={Zap} tone="accent" />
                <Stat label="RFQs" value={String(rfqs.length)} icon={Users} tone="brand" />
                <Stat label="Verification" value={verified ? 'Verified' : 'Unverified'} icon={verified ? BadgeCheck : XCircle} tone={verified ? 'success' : 'danger'} />
              </div>
            </BentoCard>
          </motion.div>

          <motion.div {...fadeUp}>
            <BentoCard accent="brand">
              <BentoCardHeader icon={Phone} title="AI calling" description="Let the AI agent negotiate" />
              <p className="text-[12px] text-ink-muted">
                Start an AI call to this vendor — the agent opens with a tailored script, records the conversation and
                extracts any quotation discussed.
              </p>
              <button
                type="button"
                onClick={() => router.push(`/calls?vendor=${vendor.id}`)}
                className="vnd-btn-primary mt-4 w-full justify-center"
              >
                <Phone size={14} aria-hidden /> Start AI call
              </button>
            </BentoCard>
          </motion.div>

          {!verified ? (
            <motion.div {...fadeUp}>
              <div className="rounded-card border border-warning/30 bg-warning/5 p-4 text-[12px] text-ink-secondary">
                <p className="font-medium text-warning">Verification pending</p>
                <p className="mt-1 text-ink-muted">
                  This vendor has no GSTIN on file — quote confidence scoring may be lower until verified.
                </p>
              </div>
            </motion.div>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-start justify-between gap-3 border-b border-border pb-2 last:border-0">
      <dt className="text-[11px] font-medium uppercase tracking-wide text-ink-muted">{label}</dt>
      <dd className="vnd-num truncate text-[13px] text-ink">{value}</dd>
    </div>
  );
}

function Stat({
  label,
  value,
  icon: Icon,
  tone,
}: {
  label: string;
  value: string;
  icon: React.ElementType;
  tone: 'brand' | 'accent' | 'success' | 'warning' | 'danger';
}) {
  const tones: Record<string, string> = {
    brand: 'bg-brand/10 text-brand',
    accent: 'bg-accent/10 text-accent',
    success: 'bg-success/10 text-success',
    warning: 'bg-warning/10 text-warning',
    danger: 'bg-danger/10 text-danger',
  };
  return (
    <div className="rounded-control border border-border bg-surface-2 p-3">
      <span className={cn('inline-flex h-7 w-7 items-center justify-center rounded-control', tones[tone])}>
        <Icon size={14} aria-hidden />
      </span>
      <p className="vnd-num mt-2 text-[18px] font-semibold leading-none">{value}</p>
      <p className="vnd-label mt-1.5">{label}</p>
    </div>
  );
}
