'use client';

import { use, useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { ArrowLeft, BadgeCheck, Building2, Download, FileText, ShieldCheck, XCircle } from 'lucide-react';
import { ApprovalModal } from '@/components/po/ApprovalModal';
import { AuditTimeline } from '@/components/po/AuditTimeline';
import {
  Button,
  ErrorBanner,
  PageHeader,
  SectionCard,
  Skeleton,
  StatusPill,
} from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api, ApiError } from '@/lib/api';
import { PO_STATUS_LABELS } from '@/lib/constants';
import { formatDate, formatDateTime, formatMoney, formatNumber, formatPercent } from '@/lib/format';
import { useSession } from '@/lib/useSession';
import type { PoStatus, PurchaseOrderDetail } from '@/types/api';

const TONE: Record<PoStatus, 'warning' | 'success' | 'danger' | 'neutral'> = {
  PENDING_APPROVAL: 'warning',
  APPROVED: 'success',
  ISSUED: 'success',
  CANCELLED: 'danger',
};

export default function PurchaseOrderPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { toast } = useToast();
  const { user, org } = useSession();
  const [detail, setDetail] = useState<PurchaseOrderDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [approveOpen, setApproveOpen] = useState(false);
  const [approving, setApproving] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [auditKey, setAuditKey] = useState(0);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setDetail(await api.getPurchaseOrder(id));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  const currency = org?.currency ?? 'INR';

  async function approve() {
    setApproving(true);
    try {
      await api.approvePurchaseOrder(id);
      toast('Purchase order approved and issued', {
        variant: 'success',
        description: 'The PDF is ready to download and the vendor has been notified.',
      });
      setApproveOpen(false);
      await load();
      setAuditKey((value) => value + 1);
    } catch (err) {
      const apiError = err as ApiError;
      toast(
        apiError.status === 403 ? 'Approver role required' : 'Approval failed',
        { variant: 'error', description: apiError.message },
      );
    } finally {
      setApproving(false);
    }
  }

  async function download() {
    if (!detail) return;
    setDownloading(true);
    try {
      const blob = await api.purchaseOrderPdfBlob(detail.po.id);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `${detail.po.po_number}.pdf`;
      anchor.click();
      URL.revokeObjectURL(url);
      toast('PO document downloaded', { variant: 'success' });
    } catch (err) {
      toast('Download failed', { variant: 'error', description: (err as Error).message });
    } finally {
      setDownloading(false);
    }
  }

  async function cancel() {
    try {
      await api.cancelPurchaseOrder(id, 'Cancelled from Vendora');
      toast('Purchase order cancelled', { variant: 'info' });
      await load();
      setAuditKey((value) => value + 1);
    } catch (err) {
      toast('Cancel failed', { variant: 'error', description: (err as Error).message });
    }
  }

  if (loading && !detail) {
    return (
      <>
        <div className="mb-6 space-y-2">
          <Skeleton className="h-3 w-24" />
          <Skeleton className="h-7 w-56" />
        </div>
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="vnd-card h-80 lg:col-span-2" />
          <div className="vnd-card h-80" />
        </div>
      </>
    );
  }

  if (error || !detail) {
    return (
      <>
        <ErrorBanner message={error ?? 'Purchase order not found'} onRetry={() => void load()} />
        <Link href="/purchase-orders" className="vnd-btn-secondary">
          <ArrowLeft size={15} aria-hidden /> Back to purchase orders
        </Link>
      </>
    );
  }

  const { po, quote, vendor, rfq } = detail;
  const canApprove = po.status === 'PENDING_APPROVAL' && Boolean(user && ['ADMIN', 'APPROVER'].includes(user.role));
  const aboveThreshold = org ? po.total_amount > org.approval_threshold_amount : false;

  return (
    <>
      <Link
        href="/purchase-orders"
        className="mb-3 inline-flex items-center gap-1 text-[12px] font-medium text-ink-secondary hover:text-ink"
      >
        <ArrowLeft size={13} aria-hidden /> All purchase orders
      </Link>

      <PageHeader
        eyebrow={po.rfq_code}
        title={po.po_number}
        description={`${rfq.title} · awarded to ${vendor.company_name}`}
        actions={
          <>
            <StatusPill label={PO_STATUS_LABELS[po.status]} tone={TONE[po.status]} />
            {po.has_pdf || po.status !== 'PENDING_APPROVAL' ? (
              <Button variant="secondary" icon={Download} loading={downloading} onClick={() => void download()}>
                PDF
              </Button>
            ) : null}
            {canApprove ? (
              <Button icon={ShieldCheck} onClick={() => setApproveOpen(true)}>
                Approve
              </Button>
            ) : null}
            {po.status === 'PENDING_APPROVAL' && user && ['ADMIN', 'BUYER'].includes(user.role) ? (
              <Button variant="danger" icon={XCircle} onClick={() => void cancel()}>
                Cancel
              </Button>
            ) : null}
          </>
        }
      />

      {po.status === 'PENDING_APPROVAL' ? (
        <div className="mb-4 flex flex-wrap items-start gap-2.5 rounded-card border border-warning-border bg-warning-soft px-4 py-3">
          <FileText size={15} className="mt-0.5 shrink-0 text-warning" aria-hidden />
          <div className="flex-1">
            <p className="text-[12px] font-medium text-warning">
              Awaiting {aboveThreshold ? 'approver' : 'sign-off'}
              {aboveThreshold ? ` — above the ${formatMoney(org?.approval_threshold_amount ?? 0, currency)} limit` : ''}
            </p>
            <p className="mt-0.5 text-[11px] leading-5 text-ink-secondary">
              Nothing has been sent to the vendor. Approving generates the GST-compliant PO and notifies{' '}
              {vendor.company_name}.
            </p>
          </div>
        </div>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <SectionCard title="Order summary" bodyClassName="">
            <table className="vnd-table">
              <thead>
                <tr>
                  <th>Item</th>
                  <th className="num">Qty</th>
                  <th className="num">Rate</th>
                  <th className="num">Amount</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>
                    <p className="text-[13px] font-medium text-ink">{rfq.item_name}</p>
                    {rfq.specs ? <p className="mt-0.5 line-clamp-2 max-w-md text-[11px] text-ink-muted">{rfq.specs}</p> : null}
                  </td>
                  <td className="num">
                    {formatNumber(quote.subtotal / Math.max(quote.unit_price, 0.01), 0)} {rfq.unit}
                  </td>
                  <td className="num">{formatMoney(quote.unit_price, currency, { decimals: 2 })}</td>
                  <td className="num">{formatMoney(quote.subtotal, currency, { decimals: 2 })}</td>
                </tr>
              </tbody>
            </table>

            <dl className="ml-auto max-w-sm space-y-1.5 px-5 py-4 text-[12px]">
              <div className="flex justify-between gap-6">
                <dt className="text-ink-secondary">Subtotal</dt>
                <dd className="vnd-num">{formatMoney(quote.subtotal, currency, { decimals: 2 })}</dd>
              </div>
              <div className="flex justify-between gap-6">
                <dt className="text-ink-secondary">Freight</dt>
                <dd className="vnd-num">{formatMoney(quote.freight_cost, currency, { decimals: 2 })}</dd>
              </div>
              <div className="flex justify-between gap-6">
                <dt className="text-ink-secondary">
                  GST {quote.gst_percent}% (CGST + SGST)
                </dt>
                <dd className="vnd-num">{formatMoney(quote.gst_amount, currency, { decimals: 2 })}</dd>
              </div>
              <div className="flex justify-between gap-6 border-t border-border pt-2">
                <dt className="font-medium text-ink">Total payable</dt>
                <dd className="vnd-num text-[15px] font-semibold text-ink">
                  {formatMoney(po.total_amount, currency, { decimals: 2 })}
                </dd>
              </div>
            </dl>
          </SectionCard>

          <div className="grid gap-4 sm:grid-cols-2">
            <SectionCard title="Vendor" bodyClassName="p-5">
              <p className="text-[13px] font-medium text-ink">{vendor.company_name}</p>
              <div className="mt-2 space-y-1 text-[12px] text-ink-secondary">
                {vendor.contact_name ? <p>{vendor.contact_name}</p> : null}
                {vendor.email ? <p className="vnd-num text-[11px]">{vendor.email}</p> : null}
                {vendor.whatsapp_number ? <p className="vnd-num text-[11px]">{vendor.whatsapp_number}</p> : null}
                {vendor.gstin ? <p className="vnd-num text-[11px]">GSTIN {vendor.gstin}</p> : null}
                <p className="text-[11px] text-ink-muted">
                  {[vendor.city, vendor.category].filter(Boolean).join(' · ')}
                </p>
              </div>
            </SectionCard>

            <SectionCard title="Terms" bodyClassName="p-5">
              <dl className="space-y-2 text-[12px]">
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-muted">Delivery</dt>
                  <dd className="vnd-num">{quote.delivery_days} days</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-muted">Payment</dt>
                  <dd className="vnd-num">{quote.credit_days} days credit</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-muted">Quote validity</dt>
                  <dd className="vnd-num">{quote.validity_date ? formatDate(quote.validity_date) : '—'}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-muted">AI confidence</dt>
                  <dd className="vnd-num">{formatPercent(quote.confidence_score * 100, 0)}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-muted">Created</dt>
                  <dd className="vnd-num">{formatDateTime(po.created_at)}</dd>
                </div>
                {po.approved_at ? (
                  <div className="flex justify-between gap-3 border-t border-border pt-2">
                    <dt className="text-ink-muted">Approved</dt>
                    <dd className="text-right">
                      <span className="vnd-num block">{formatDateTime(po.approved_at)}</span>
                      <span className="text-[11px] text-ink-muted">{po.approved_by_name ?? '—'}</span>
                    </dd>
                  </div>
                ) : null}
              </dl>
              {po.notes ? (
                <p className="mt-3 border-t border-border pt-2 text-[11px] leading-5 text-ink-secondary">{po.notes}</p>
              ) : null}
            </SectionCard>
          </div>
        </div>

        <div className="space-y-4">
          <SectionCard
            title="Audit trail"
            description="Immutable, tenant-scoped event log."
            action={
              po.status === 'ISSUED' ? (
                <span className="vnd-pill-success">
                  <BadgeCheck size={11} aria-hidden /> Issued
                </span>
              ) : null
            }
            bodyClassName="p-5"
          >
            <div key={auditKey}>
              <AuditTimeline entityId={po.id} entityType="purchase_order" />
            </div>
          </SectionCard>

          <SectionCard title="Sourcing origin" bodyClassName="p-5">
            <div className="space-y-2.5">
              <Link
                href={`/rfqs/${po.rfq_id}`}
                className="flex items-center gap-2 text-[12px] font-medium text-accent hover:underline"
              >
                <FileText size={13} aria-hidden />
                {po.rfq_code}
              </Link>
              <div className="flex items-center gap-2 text-[12px] text-ink-secondary">
                <Building2 size={13} className="text-ink-muted" aria-hidden />
                {vendor.company_name}
              </div>
              <div className="rounded-control border border-border bg-canvas px-3 py-2">
                <p className="vnd-label">Score at award</p>
                <p className="vnd-num mt-0.5 text-[15px] font-semibold text-ink">{quote.ai_score.toFixed(1)}</p>
                <p className="text-[11px] text-ink-muted">weighted across cost, delivery, rating, credit</p>
              </div>
            </div>
          </SectionCard>
        </div>
      </div>

      <ApprovalModal
        key={approveOpen ? 'open' : 'closed'}
        open={approveOpen}
        onClose={() => setApproveOpen(false)}
        detail={detail}
        org={org}
        user={user}
        submitting={approving}
        onConfirm={() => void approve()}
      />
    </>
  );
}
