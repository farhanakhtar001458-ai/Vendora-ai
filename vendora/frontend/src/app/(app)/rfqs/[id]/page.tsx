'use client';

import { use, useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  ArrowLeft,
  CalendarClock,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  FileText,
  Package,
  PhoneCall,
  Plus,
  Send,
  ShoppingCart,
  Users,
  XCircle,
} from 'lucide-react';
import { ComparisonMatrix } from '@/components/rfq/ComparisonMatrix';
import { NegotiationPanel } from '@/components/rfq/NegotiationPanel';
import { QuoteUploadModal } from '@/components/rfq/QuoteUploadModal';
import { SimulateVendorReply } from '@/components/rfq/SimulateVendorReply';
import {
  Button,
  EmptyState,
  ErrorBanner,
  Modal,
  PageHeader,
  SectionCard,
  Skeleton,
  StatusPill,
} from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api, ApiError } from '@/lib/api';
import { CHANNEL_LABELS, QUOTE_STATUS_STYLES, RFQ_STATUS_LABELS } from '@/lib/constants';
import { daysUntil, formatDate, formatDateTime, formatMoney, formatNumber, formatPercent, relativeTime } from '@/lib/format';
import { cn } from '@/lib/cn';
import { useCapabilities } from '@/lib/useCapabilities';
import { useSession } from '@/lib/useSession';
import type {
  Comparison,
  ComparisonRow,
  NegotiationDraft,
  PurchaseOrder,
  Quote,
  RfqDetail,
} from '@/types/api';

const TONE: Record<string, 'neutral' | 'accent' | 'success' | 'warning' | 'danger'> = {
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

const CLOSED_STATUSES = new Set(['PO_ISSUED', 'CANCELLED', 'CLOSED']);

export default function RfqDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const { toast } = useToast();
  const { user, org } = useSession();
  const { devSimulator } = useCapabilities();

  const [detail, setDetail] = useState<RfqDetail | null>(null);
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [drafts, setDrafts] = useState<NegotiationDraft[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [selectedRow, setSelectedRow] = useState<ComparisonRow | null>(null);
  const [awardOpen, setAwardOpen] = useState(false);
  const [awarding, setAwarding] = useState(false);
  const [dispatching, setDispatching] = useState(false);
  const [exporting, setExporting] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [detailRes, comparisonRes, draftsRes] = await Promise.all([
        api.getRfq(id),
        api.comparison(id).catch(() => null),
        api.listNegotiations(id).catch(() => ({ items: [], total: 0, limit: 0, offset: 0 })),
      ]);
      setDetail(detailRes);
      setComparison(comparisonRes);
      setDrafts(draftsRes.items);
      if (comparisonRes) {
        setSelectedRow((current) => {
          const keep = current && comparisonRes.rows.find((row) => row.quote_id === current.quote_id);
          return keep ?? comparisonRes.rows.find((row) => row.is_best_score) ?? comparisonRes.rows[0] ?? null;
        });
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  const refreshComparison = useCallback(async () => {
    try {
      const [detailRes, comparisonRes] = await Promise.all([api.getRfq(id), api.comparison(id)]);
      setDetail(detailRes);
      setComparison(comparisonRes);
      setSelectedRow((current) => {
        const keep = current && comparisonRes.rows.find((row) => row.quote_id === current.quote_id);
        return keep ?? comparisonRes.rows.find((row) => row.is_best_score) ?? comparisonRes.rows[0] ?? null;
      });
    } catch (err) {
      toast('Could not refresh the matrix', { variant: 'error', description: (err as Error).message });
    }
  }, [id, toast]);

  const rfq = detail?.rfq;
  const currency = rfq?.target_currency ?? 'INR';
  const isLocked = rfq ? CLOSED_STATUSES.has(rfq.status) : false;
  const canCreatePo = Boolean(user && ['ADMIN', 'BUYER'].includes(user.role)) && !isLocked;
  const canDraft = Boolean(user && ['ADMIN', 'BUYER'].includes(user.role)) && !isLocked;
  const aboveThreshold = Boolean(
    org && selectedRow && selectedRow.total_landed_cost > org.approval_threshold_amount,
  );

  const vendorOptions = useMemo(() => detail?.vendors ?? [], [detail]);

  async function dispatch() {
    setDispatching(true);
    try {
      await api.dispatchRfq(id, {});
      toast('RFQ dispatched', { variant: 'success', description: 'Vendors have been notified over their configured channels.' });
      await refreshComparison();
    } catch (err) {
      toast('Dispatch failed', { variant: 'error', description: (err as Error).message });
    } finally {
      setDispatching(false);
    }
  }

  async function exportMatrix(format: 'csv' | 'xlsx') {
    setExporting(true);
    try {
      const blob = await api.exportRfq(id, format);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `${rfq?.rfq_code ?? 'vendora-rfq'}-comparison.${format}`;
      anchor.click();
      URL.revokeObjectURL(url);
      toast(`${format.toUpperCase()} exported`, { variant: 'success' });
    } catch (err) {
      toast('Export failed', { variant: 'error', description: (err as Error).message });
    } finally {
      setExporting(false);
    }
  }

  async function award() {
    if (!selectedRow) return;
    setAwarding(true);
    try {
      const po: PurchaseOrder = await api.createPurchaseOrder({
        rfq_id: id,
        quote_id: selectedRow.quote_id,
      });
      toast(`Purchase order ${po.po_number} created`, {
        variant: 'success',
        description: po.status === 'PENDING_APPROVAL' ? 'Waiting for approver sign-off.' : 'Ready to download.',
      });
      setAwardOpen(false);
      router.push(`/purchase-orders/${po.id}`);
    } catch (err) {
      const apiError = err as ApiError;
      toast('Could not create purchase order', { variant: 'error', description: apiError.message });
    } finally {
      setAwarding(false);
    }
  }

  async function cancelRfq() {
    try {
      await api.cancelRfq(id, 'Cancelled by buyer');
      toast('RFQ cancelled', { variant: 'info' });
      await refreshComparison();
    } catch (err) {
      toast('Cancel failed', { variant: 'error', description: (err as Error).message });
    }
  }

  if (loading && !detail) {
    return (
      <>
        <div className="mb-6 space-y-2">
          <Skeleton className="h-3 w-24" />
          <Skeleton className="h-7 w-72" />
          <Skeleton className="h-3.5 w-96" />
        </div>
        <div className="vnd-card h-64" />
      </>
    );
  }

  if (error || !rfq) {
    return (
      <>
        <ErrorBanner message={error ?? 'RFQ not found'} onRetry={() => void load()} />
        <Link href="/rfqs" className="vnd-btn-secondary">
          <ArrowLeft size={15} aria-hidden /> Back to RFQs
        </Link>
      </>
    );
  }

  const days = daysUntil(rfq.deadline);

  return (
    <>
      <Link
        href="/rfqs"
        className="mb-3 inline-flex items-center gap-1 text-[12px] font-medium text-ink-secondary hover:text-ink"
      >
        <ArrowLeft size={13} aria-hidden /> All RFQs
      </Link>

      <PageHeader
        eyebrow={rfq.rfq_code}
        title={rfq.title}
        description={`${formatNumber(rfq.quantity, 0)} ${rfq.unit} of ${rfq.item_name} · created by ${rfq.created_by_name} ${relativeTime(rfq.created_at)}`}
        actions={
          <>
            <StatusPill label={RFQ_STATUS_LABELS[rfq.status]} tone={TONE[rfq.status]} />
            {devSimulator ? (
              <SimulateVendorReply
                rfqId={rfq.id}
                vendors={vendorOptions}
                disabled={isLocked || vendorOptions.length === 0}
                onQuote={() => void refreshComparison()}
              />
            ) : null}
            <Button
              variant="secondary"
              icon={Download}
              loading={exporting}
              onClick={() => void exportMatrix('xlsx')}
              disabled={!comparison || comparison.rows.length === 0}
            >
              Excel
            </Button>
            <Button
              variant="secondary"
              icon={FileSpreadsheet}
              onClick={() => void exportMatrix('csv')}
              disabled={!comparison || comparison.rows.length === 0}
            >
              CSV
            </Button>
            {rfq.status === 'DRAFT' ? (
              <Button icon={Send} loading={dispatching} onClick={() => void dispatch()}>
                Dispatch
              </Button>
            ) : null}
            <Button
              variant={rfq.status === 'DRAFT' ? 'secondary' : 'primary'}
              icon={Plus}
              onClick={() => setUploadOpen(true)}
              disabled={isLocked}
            >
              Add quote
            </Button>
            {canCreatePo ? (
              <Link href={`/voice/new?rfq_id=${rfq.id}`} className="vnd-btn-secondary">
                <PhoneCall size={15} aria-hidden />
                Voice campaign
              </Link>
            ) : null}
          </>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetaCard
          icon={Package}
          label="Requirement"
          value={`${formatNumber(rfq.quantity, 0)} ${rfq.unit}`}
          hint={rfq.item_name}
        />
        <MetaCard
          icon={CalendarClock}
          label="Deadline"
          value={formatDate(rfq.deadline)}
          hint={days === null ? undefined : days < 0 ? `${Math.abs(days)} days overdue` : `${days} days left`}
          tone={days !== null && days < 0 && !isLocked ? 'danger' : undefined}
        />
        <MetaCard
          icon={Users}
          label="Coverage"
          value={`${rfq.quote_count} / ${rfq.vendor_count}`}
          hint="quotes received"
        />
        <MetaCard
          icon={ShoppingCart}
          label="Target budget"
          value={rfq.target_budget !== null ? formatMoney(rfq.target_budget, currency) : '—'}
          hint={
            comparison && comparison.lowest_landed_cost !== null && rfq.target_budget !== null
              ? comparison.lowest_landed_cost <= rfq.target_budget
                ? 'within budget'
                : 'best quote over budget'
              : 'no budget set'
          }
          tone={
            comparison && comparison.lowest_landed_cost !== null && rfq.target_budget !== null
              ? comparison.lowest_landed_cost <= rfq.target_budget
                ? 'success'
                : 'warning'
              : undefined
          }
        />
      </div>

      <div className="mt-4">
        <SectionCard
          title="Comparison matrix"
          description="Click a row to review a vendor before awarding."
          action={
            comparison && comparison.rows.length > 0 && canCreatePo ? (
              <Button onClick={() => setAwardOpen(true)} disabled={!selectedRow} icon={ShoppingCart}>
                Award to {selectedRow?.vendor_name ?? 'winning vendor'}
              </Button>
            ) : null
          }
          bodyClassName=""
        >
          {comparison ? (
            <ComparisonMatrix
              comparison={comparison}
              selectedQuoteId={selectedRow?.quote_id}
              onSelect={setSelectedRow}
              locked={isLocked}
            />
          ) : (
            <div className="p-5">
              <EmptyState
                icon={FileText}
                title="Comparison unavailable"
                description="Quotes will appear here as soon as vendors respond."
              />
            </div>
          )}
        </SectionCard>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-5">
        <div className="lg:col-span-3 space-y-4">
          <SectionCard
            title="Quotes"
            description={`${detail?.quotes.length ?? 0} received`}
            action={
              <Button variant="secondary" icon={Plus} onClick={() => setUploadOpen(true)} disabled={isLocked}>
                Add
              </Button>
            }
            bodyClassName=""
          >
            {detail && detail.quotes.length > 0 ? (
              <ul className="divide-y divide-border">
                {detail.quotes.map((quote) => (
                  <QuoteRow
                    key={quote.id}
                    quote={quote}
                    currency={currency}
                    rfqQuantity={rfq.quantity}
                    rfqUnit={rfq.unit}
                  />
                ))}
              </ul>
            ) : (
              <div className="p-5">
                <EmptyState
                  icon={FileText}
                  title="No quotes yet"
                  description={
                    rfq.status === 'DRAFT'
                      ? 'Dispatch the RFQ first, then upload or paste vendor responses.'
                      : 'Upload a quotation, paste a WhatsApp reply, or simulate one in dev.'
                  }
                  action={
                    <Button icon={Plus} onClick={() => setUploadOpen(true)} disabled={isLocked}>
                      Add quote
                    </Button>
                  }
                />
              </div>
            )}
          </SectionCard>

          <SectionCard title="Dispatch log" description="Who received this RFQ and how." bodyClassName="">
            {detail && detail.vendors.length > 0 ? (
              <table className="vnd-table">
                <thead>
                  <tr>
                    <th>Vendor</th>
                    <th>Channel</th>
                    <th>Status</th>
                    <th className="num">Sent</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.vendors.map((vendor) => (
                    <tr key={vendor.id}>
                      <td>
                        <p className="text-[13px] font-medium text-ink">{vendor.vendor_name}</p>
                        <p className="text-[11px] text-ink-muted">{vendor.vendor_email ?? vendor.vendor_whatsapp ?? '—'}</p>
                      </td>
                      <td className="text-[12px]">{CHANNEL_LABELS[vendor.dispatch_channel]}</td>
                      <td>
                        <StatusPill
                          label={vendor.dispatch_status}
                          tone={
                            vendor.dispatch_status === 'FAILED'
                              ? 'danger'
                              : vendor.dispatch_status === 'SENT' || vendor.dispatch_status === 'RECEIVED'
                                ? 'success'
                                : 'neutral'
                          }
                        />
                        {vendor.last_error ? (
                          <p className="mt-0.5 text-[10px] text-danger">{vendor.last_error}</p>
                        ) : null}
                      </td>
                      <td className="num text-[12px]">{vendor.dispatched_at ? formatDateTime(vendor.dispatched_at) : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="px-5 py-8 text-center text-[12px] text-ink-muted">No vendors linked yet.</p>
            )}
          </SectionCard>
        </div>

        <div className="lg:col-span-2 space-y-4">
          <NegotiationPanel
            rfqId={rfq.id}
            drafts={drafts}
            currency={currency}
            canDraft={canDraft}
            devMode={devSimulator}
            onDraft={setDrafts}
            onSent={(draft) =>
              setDrafts((current) => {
                const exists = current.some((item) => item.id === draft.id);
                return exists ? current.map((item) => (item.id === draft.id ? draft : item)) : [draft, ...current];
              })
            }
          />

          <SectionCard title="Specification" bodyClassName="p-5">
            <p className="whitespace-pre-wrap text-[12px] leading-6 text-ink-secondary">
              {rfq.specs || 'No specification captured for this RFQ.'}
            </p>
            <dl className="mt-4 space-y-2 border-t border-border pt-3 text-[12px]">
              <div className="flex justify-between gap-3">
                <dt className="text-ink-muted">Dispatched</dt>
                <dd className="vnd-num">{rfq.dispatched_at ? formatDateTime(rfq.dispatched_at) : 'Not yet'}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-ink-muted">Savings potential</dt>
                <dd className="vnd-num text-success">
                  {comparison ? formatMoney(comparison.potential_savings, currency) : '—'}
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-ink-muted">Spread</dt>
                <dd className="vnd-num">
                  {comparison ? formatPercent(comparison.savings_percent) : '—'}
                </dd>
              </div>
            </dl>
            {!isLocked && canCreatePo ? (
              <div className="mt-4 border-t border-border pt-3">
                <Button variant="danger" icon={XCircle} onClick={() => void cancelRfq()} className="h-8 text-[12px]">
                  Cancel RFQ
                </Button>
              </div>
            ) : null}
          </SectionCard>
        </div>
      </div>

      <QuoteUploadModal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        rfqId={rfq.id}
        vendors={vendorOptions}
        onIngested={() => void refreshComparison()}
      />

      <Modal
        open={awardOpen}
        onClose={() => setAwardOpen(false)}
        title="Award this RFQ"
        description="A purchase order is created in draft and routed to an approver. Nothing is sent to the vendor yet."
        footer={
          <>
            <Button variant="secondary" onClick={() => setAwardOpen(false)} disabled={awarding}>
              Cancel
            </Button>
            <Button onClick={() => void award()} loading={awarding} icon={CheckCircle2}>
              Create purchase order
            </Button>
          </>
        }
      >
        {selectedRow ? (
          <div className="space-y-3">
            <div className="rounded-card border border-border bg-canvas p-4">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-[13px] font-medium text-ink">{selectedRow.vendor_name}</p>
                  <p className="text-[11px] text-ink-secondary">
                    Rank #{selectedRow.rank} · score {selectedRow.ai_score.toFixed(1)}
                  </p>
                </div>
                <p className="vnd-num text-[16px] font-semibold text-ink">
                  {formatMoney(selectedRow.total_landed_cost, currency, { decimals: 2 })}
                </p>
              </div>
              <dl className="mt-3 grid grid-cols-2 gap-2 border-t border-border pt-3 text-[11px]">
                <div className="flex justify-between">
                  <dt className="text-ink-muted">Unit price</dt>
                  <dd className="vnd-num">{formatMoney(selectedRow.unit_price, currency, { decimals: 2 })}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-ink-muted">GST</dt>
                  <dd className="vnd-num">{selectedRow.gst_percent}%</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-ink-muted">Delivery</dt>
                  <dd className="vnd-num">{selectedRow.delivery_days} days</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-ink-muted">Credit</dt>
                  <dd className="vnd-num">{selectedRow.credit_days} days</dd>
                </div>
              </dl>
            </div>
            {aboveThreshold ? (
              <div className="rounded-control border border-warning-border bg-warning-soft px-3 py-2">
                <p className="text-[11px] font-medium text-warning">
                  Above {formatMoney(org?.approval_threshold_amount ?? 0, currency)} approval limit
                </p>
                <p className="mt-0.5 text-[11px] leading-5 text-ink-secondary">
                  This PO will be created as <span className="font-medium text-ink">pending approval</span> and
                  needs the Approver role before it can be issued.
                </p>
              </div>
            ) : (
              <p className="text-[11px] leading-5 text-ink-secondary">
                Within your {formatMoney(org?.approval_threshold_amount ?? 0, currency)} approval limit — the PO
                is created pending approval and every step is written to the audit trail.
              </p>
            )}
          </div>
        ) : null}
      </Modal>
    </>
  );
}

function MetaCard({
  icon: Icon,
  label,
  value,
  hint,
  tone,
}: {
  icon: React.ElementType;
  label: string;
  value: string;
  hint?: string;
  tone?: 'danger' | 'success' | 'warning';
}) {
  return (
    <div className="vnd-card-padded">
      <div className="flex items-start justify-between">
        <p className="vnd-label">{label}</p>
        <Icon size={14} className="text-ink-muted" aria-hidden />
      </div>
      <p className="mt-2 text-[16px] font-semibold text-ink">{value}</p>
      {hint ? (
        <p
          className={cn(
            'mt-0.5 text-[11px]',
            tone === 'danger' ? 'text-danger' : tone === 'success' ? 'text-success' : tone === 'warning' ? 'text-warning' : 'text-ink-muted',
          )}
        >
          {hint}
        </p>
      ) : null}
    </div>
  );
}

function QuoteRow({
  quote,
  currency,
  rfqQuantity,
  rfqUnit,
}: {
  quote: Quote;
  currency: string;
  rfqQuantity: number;
  rfqUnit: string;
}) {
  return (
    <li className="px-5 py-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-[13px] font-medium text-ink">{quote.vendor_name}</p>
            <StatusPill
              label={quote.status}
              tone={
                QUOTE_STATUS_STYLES[quote.status] === 'vnd-pill-success'
                  ? 'success'
                  : QUOTE_STATUS_STYLES[quote.status] === 'vnd-pill-danger'
                    ? 'danger'
                    : QUOTE_STATUS_STYLES[quote.status] === 'vnd-pill-accent'
                      ? 'accent'
                      : 'neutral'
              }
            />
            <span className="vnd-num text-[11px] text-ink-muted">
              conf {(quote.confidence_score * 100).toFixed(0)}%
            </span>
          </div>
          <p className="vnd-num mt-0.5 text-[11px] text-ink-secondary">
            {formatMoney(quote.unit_price, currency, { decimals: 2 })} / {rfqUnit.toLowerCase()} ×{' '}
            {formatNumber(quote.quantity ?? rfqQuantity, 0)} · GST {quote.gst_percent}% · freight{' '}
            {formatMoney(quote.freight_cost, currency)} · {quote.delivery_days}d delivery · {quote.credit_days}d credit
          </p>
          {quote.anomalies.length > 0 ? (
            <ul className="mt-1 space-y-0.5">
              {quote.anomalies.slice(0, 3).map((anomaly, index) => (
                <li
                  key={`${quote.id}-${index}`}
                  className={cn(
                    'text-[10px]',
                    anomaly.severity === 'danger' ? 'text-danger' : anomaly.severity === 'warning' ? 'text-warning' : 'text-ink-muted',
                  )}
                >
                  {anomaly.message}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
        <div className="text-right">
          <p className="vnd-num text-[13px] font-semibold text-ink">
            {formatMoney(quote.total_landed_cost, currency, { decimals: 2 })}
          </p>
          <p className="text-[10px] text-ink-muted">{relativeTime(quote.created_at)}</p>
        </div>
      </div>
    </li>
  );
}
