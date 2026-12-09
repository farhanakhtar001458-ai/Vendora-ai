'use client';

import * as React from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { motion, AnimatePresence } from 'framer-motion';
import {
  AlertTriangle,
  Phone,
  PhoneCall,
  PhoneOff,
  Sparkles,
  CheckCircle2,
  Clock,
  Loader2,
  X,
  XCircle,
} from 'lucide-react';
import { BentoCard, BentoCardHeader } from '@/components/ui/BentoCard';
import { VendorAvatar } from '@/components/ui/VendorAvatar';
import { Waveform } from '@/components/ui/Waveform';
import { Skeleton, EmptyState, ErrorBanner } from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api } from '@/lib/api';
import { cn } from '@/lib/cn';
import { formatDuration, relativeTime } from '@/lib/format';
import type { CallDetail, CallProviderStatus, CallSession, Vendor } from '@/types/api';

const STATUS_STYLES: Record<string, string> = {
  QUEUED: 'vnd-pill-neutral',
  RINGING: 'vnd-pill-accent',
  ACTIVE: 'vnd-pill-accent',
  COMPLETED: 'vnd-pill-success',
  FAILED: 'vnd-pill-danger',
  CANCELLED: 'vnd-pill-neutral',
};

const fadeUp = {
  initial: { opacity: 0, y: 8 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.3, ease: [0.32, 0.72, 0, 1] as const },
};

export default function CallsPage() {
  const searchParams = useSearchParams();
  const preselectVendor = searchParams.get('vendor');
  const { toast } = useToast();

  const [calls, setCalls] = React.useState<CallSession[]>([]);
  const [vendors, setVendors] = React.useState<Vendor[]>([]);
  const [provider, setProvider] = React.useState<CallProviderStatus | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [activeId, setActiveId] = React.useState<string | null>(null);
  const [detail, setDetail] = React.useState<CallDetail | null>(null);
  const [startOpen, setStartOpen] = React.useState(false);
  const [transcribing, setTranscribing] = React.useState(false);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [callPage, vendorPage, providerStatus] = await Promise.all([
        api.listCalls({ limit: 50 }),
        api.listVendors({ limit: 100, include_archived: false }),
        api.callProvider(),
      ]);
      setCalls(callPage.items);
      setVendors(vendorPage.items);
      setProvider(providerStatus);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  const openDetail = React.useCallback(
    async (id: string) => {
      setActiveId(id);
      setDetail(null);
      try {
        const call = await api.getCall(id);
        setDetail(call);
      } catch (err) {
        setError((err as Error).message);
        setActiveId(null);
      }
    },
    [],
  );

  const active = React.useMemo(
    () => calls.find((c) => c.id === activeId) ?? null,
    [calls, activeId],
  );
  const isLive = active?.status === 'ACTIVE' || active?.status === 'RINGING' || active?.status === 'QUEUED';

  // Live duration ticker for in-progress calls.
  const [now, setNow] = React.useState(Date.now());
  React.useEffect(() => {
    if (!isLive) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [isLive]);

  const activeDuration = React.useMemo(() => {
    if (!active?.started_at) return 0;
    const started = new Date(active.started_at).getTime();
    const end = active.ended_at ? new Date(active.ended_at).getTime() : now;
    return Math.max(0, Math.floor((end - started) / 1000));
  }, [active, now]);

  const refreshActive = React.useCallback(async () => {
    if (!activeId) return;
    try {
      const call = await api.getCall(activeId);
      setDetail(call);
      setCalls((current) => current.map((c) => (c.id === call.id ? { ...c, ...call } : c)));
    } catch {
      /* transient */
    }
  }, [activeId]);

  React.useEffect(() => {
    if (!isLive) return;
    const timer = setInterval(() => void refreshActive(), 4000);
    return () => clearInterval(timer);
  }, [isLive, refreshActive]);

  const completeCall = React.useCallback(
    async (id: string) => {
      setTranscribing(true);
      try {
        const call = await api.completeCall(id);
        setDetail((current) => (current ? { ...current, ...call } : { ...call, transcripts: [] }));
        setCalls((current) => current.map((c) => (c.id === id ? call : c)));
        toast('Call finalized — AI summary generated', { variant: 'success' });
      } catch (err) {
        toast('Could not finalize the call', { variant: 'error', description: (err as Error).message });
      } finally {
        setTranscribing(false);
      }
    },
    [toast],
  );

  const cancelCall = React.useCallback(
    async (id: string) => {
      try {
        const call = await api.cancelCall(id);
        setDetail((current) => (current ? { ...current, ...call } : { ...call, transcripts: [] }));
        setCalls((current) => current.map((c) => (c.id === id ? call : c)));
        toast('Call cancelled', { variant: 'info' });
      } catch (err) {
        toast('Could not cancel the call', { variant: 'error', description: (err as Error).message });
      }
    },
    [toast],
  );

  const completed = calls.filter((c) => c.status === 'COMPLETED');
  const inProgress = calls.filter((c) => c.status === 'ACTIVE' || c.status === 'RINGING' || c.status === 'QUEUED');

  return (
    <div>
      <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="vnd-label mb-1.5">AI Phone Agent</p>
          <h1 className="vnd-page-title flex items-center gap-2">
            <span className="vnd-ai-glow flex h-8 w-8 items-center justify-center rounded-xl text-white">
              <PhoneCall size={17} aria-hidden />
            </span>
            AI Calls
          </h1>
          <p className="mt-1.5 max-w-xl text-[13px] text-ink-secondary">
            The AI calls your vendors, negotiates in real time, and extracts quotations — every session is transcribed
            and summarized automatically.
          </p>
        </div>
        <button type="button" onClick={() => setStartOpen(true)} className="vnd-btn-primary">
          <Phone size={15} aria-hidden /> Start AI call
        </button>
      </div>

      {!provider?.configured ? (
        <div className="mb-4 flex items-start gap-2.5 rounded-card border border-warning/30 bg-warning/5 px-4 py-3">
          <AlertTriangle size={16} className="mt-0.5 shrink-0 text-warning" aria-hidden />
          <p className="text-[12.5px] text-ink-secondary">
            Telephony isn&apos;t configured yet ({provider?.provider ?? 'unconfigured'}). Calls start as live sessions
            with a generated script and transcript recording — connect a provider (e.g. <code className="vnd-num">TELEPHONY_PROVIDER=twilio</code>)
            for real outbound dialing.
          </p>
        </div>
      ) : null}

      {error ? <ErrorBanner message={error} onRetry={() => void load()} /> : null}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_400px]">
        {/* ---- History ---- */}
        <div>
          <div className="mb-3 flex flex-wrap gap-4 text-[12px]">
            <span className="vnd-num text-ink-secondary">
              <Clock size={12} className="inline align-middle" aria-hidden /> {inProgress.length} in progress
            </span>
            <span className="vnd-num text-ink-secondary">
              <CheckCircle2 size={12} className="inline align-middle" aria-hidden /> {completed.length} completed
            </span>
          </div>

          {loading ? (
            <div className="space-y-3">
              {Array.from({ length: 4 }).map((_, i) => (
                <Skeleton key={i} className="h-24 rounded-card" />
              ))}
            </div>
          ) : calls.length ? (
            <motion.ul className="space-y-3" initial="hidden" animate="visible" variants={fadeUp}>
              {[...calls].sort((a, b) => b.started_at.localeCompare(a.started_at)).map((call) => (
                <motion.li key={call.id} variants={fadeUp}>
                  <button
                    type="button"
                    onClick={() => void openDetail(call.id)}
                    className={cn(
                      'w-full rounded-card border bg-surface p-4 text-left transition-all hover:-translate-y-0.5',
                      call.id === activeId ? 'border-brand/40 bg-surface-2' : 'border-border hover:border-brand/30',
                    )}
                  >
                    <div className="flex items-center gap-3">
                      <VendorAvatar name={call.vendor_name} size={40} />
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-[14px] font-semibold">{call.vendor_name}</p>
                        <p className="vnd-num text-[11px] text-ink-muted">
                          {relativeTime(call.started_at)} · {formatDuration(call.duration_seconds)} · {call.transcript_count} messages
                        </p>
                      </div>
                      <span className={cn('vnd-pill shrink-0', STATUS_STYLES[call.status] ?? 'vnd-pill-neutral')}>
                        {call.status}
                      </span>
                    </div>
                    {call.summary ? (
                      <p className="mt-2.5 line-clamp-2 text-[12px] text-ink-muted">{call.summary}</p>
                    ) : null}
                  </button>
                </motion.li>
              ))}
            </motion.ul>
          ) : (
            <div className="vnd-card">
              <EmptyState
                icon={PhoneCall}
                title="No calls yet"
                description="Start an AI call and the agent will negotiate with the vendor while transcribing the conversation."
                action={
                  <button type="button" onClick={() => setStartOpen(true)} className="vnd-btn-primary">
                    <Phone size={15} aria-hidden /> Start AI call
                  </button>
                }
              />
            </div>
          )}
        </div>

        {/* ---- Active session panel ---- */}
        <div>
          <AnimatePresence mode="wait">
            {detail ? (
              <motion.div
                key={detail.id}
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -10 }}
                className="sticky top-4"
              >
                <BentoCard accent="brand">
                  <div className="mb-3 flex items-start justify-between">
                    <div className="flex items-center gap-3">
                      <VendorAvatar name={detail.vendor_name} size={42} />
                      <div>
                        <p className="text-[14px] font-semibold leading-tight">{detail.vendor_name}</p>
                        <p className="vnd-num text-[11px] text-ink-muted">{formatDuration(activeDuration)} live</p>
                      </div>
                    </div>
                    <span className={cn('vnd-pill', STATUS_STYLES[detail.status] ?? 'vnd-pill-neutral')}>
                      {detail.status}
                    </span>
                  </div>

                  {isLive ? (
                    <div className="mb-3 rounded-control border border-brand/20 bg-brand/5">
                      <Waveform active />
                    </div>
                  ) : (
                    <div className="mb-3 rounded-control border border-border bg-surface-2">
                      <Waveform active={false} bars={20} />
                    </div>
                  )}

                  {detail.script ? (
                    <details className="mb-3 rounded-control border border-border bg-surface-2 p-3">
                      <summary className="flex cursor-pointer items-center gap-1.5 text-[11px] font-medium text-ink-muted">
                        <Sparkles size={12} aria-hidden /> AI call script
                      </summary>
                      <p className="mt-2 text-[12px] leading-relaxed text-ink-secondary whitespace-pre-wrap">
                        {detail.script}
                      </p>
                    </details>
                  ) : null}

                  <div className="mb-3 max-h-64 space-y-2 overflow-y-auto pr-1">
                    {detail.transcripts.length ? (
                      detail.transcripts.map((segment, index) => (
                        <div
                          key={`${segment.created_at}-${index}`}
                          className={cn(
                            'flex',
                            segment.speaker === 'AI' ? 'justify-start' : segment.speaker === 'VENDOR' ? 'justify-end' : 'justify-center',
                          )}
                        >
                          <div
                            className={cn(
                              'max-w-[85%] rounded-2xl px-3 py-2 text-[12px] leading-relaxed',
                              segment.speaker === 'AI' && 'border border-brand/25 bg-brand/10',
                              segment.speaker === 'VENDOR' && 'border border-border bg-surface-2',
                              segment.speaker === 'SYSTEM' && 'border border-transparent bg-transparent font-medium text-ink-muted',
                            )}
                          >
                            {segment.speaker === 'SYSTEM' ? (
                              <span>{segment.content}</span>
                            ) : (
                              <>
                                <span className="mb-0.5 block vnd-num text-[10px] text-ink-muted">
                                  {segment.speaker}
                                </span>
                                {segment.content}
                              </>
                            )}
                          </div>
                        </div>
                      ))
                    ) : (
                      <p className="py-4 text-center text-[12px] text-ink-muted">
                        Transcript will stream here during the call.
                      </p>
                    )}
                  </div>

                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => void completeCall(detail.id)}
                      disabled={transcribing || !isLive}
                      className="vnd-btn-primary h-9 flex-1 justify-center text-[12px] disabled:opacity-50"
                    >
                      {transcribing ? (
                        <>
                          <Loader2 size={13} className="animate-spin" aria-hidden /> Finalizing…
                        </>
                      ) : (
                        <>
                          <CheckCircle2 size={14} aria-hidden /> Complete
                        </>
                      )}
                    </button>
                    <button
                      type="button"
                      onClick={() => void cancelCall(detail.id)}
                      disabled={!isLive}
                      className="vnd-btn-secondary h-9 flex-1 justify-center text-[12px] disabled:opacity-50"
                    >
                      <XCircle size={14} aria-hidden /> Cancel
                    </button>
                  </div>

                  {detail.status === 'COMPLETED' && detail.summary ? (
                    <div className="mt-3 space-y-3 rounded-control border border-success/20 bg-success/5 p-3">
                      <div>
                        <p className="vnd-label mb-1">AI call summary</p>
                        <p className="text-[12px] leading-relaxed text-ink-secondary">{detail.summary}</p>
                      </div>
                      <div>
                        <p className="vnd-label mb-1">Negotiation status</p>
                        <span className="vnd-pill vnd-pill-success">{detail.negotiation_status}</span>
                      </div>
                      {Object.keys(detail.extracted_quote).length ? (
                        <div>
                          <p className="vnd-label mb-1">Extracted quotation</p>
                          <div className="space-y-1 rounded-control border border-border bg-surface p-2.5">
                            {Object.entries(detail.extracted_quote).map(([key, value]) => (
                              <div key={key} className="flex items-center justify-between gap-3 text-[12px]">
                                <span className="capitalize text-ink-muted">{key.replace(/_/g, ' ')}</span>
                                <span className="vnd-num font-medium">{String(value)}</span>
                              </div>
                            ))}
                          </div>
                        </div>
                      ) : null}
                    </div>
                  ) : null}

                  {detail.status === 'FAILED' && detail.error ? (
                    <div className="mt-3 rounded-control border border-danger/20 bg-danger/5 p-3 text-[12px] text-danger">
                      {detail.error}
                    </div>
                  ) : null}

                  <p className="mt-3 text-[11px] text-ink-muted">
                    Vendor: <Link href={`/vendors?vendor=${detail.vendor_id}`} className="text-accent hover:underline">open profile</Link>
                  </p>
                </BentoCard>
              </motion.div>
            ) : (
              <motion.div
                key="empty"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                className="sticky top-4"
              >
                <BentoCard>
                  <BentoCardHeader icon={PhoneCall} title="Call details" />
                  <div className="flex flex-col items-center gap-2 py-8 text-center">
                    <span className="flex h-14 w-14 items-center justify-center rounded-card bg-surface-2 text-ink-muted">
                      <PhoneOff size={22} aria-hidden />
                    </span>
                    <p className="text-[13px] font-medium">No call selected</p>
                    <p className="max-w-[240px] text-[12px] text-ink-muted">
                      Pick a call from the history to see its live transcript, summary and extracted quotation.
                    </p>
                  </div>
                </BentoCard>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>

      <AnimatePresence>
        {startOpen ? (
          <StartCallModal
            key="start-modal"
            vendors={vendors}
            preselectVendor={preselectVendor}
            onClose={() => setStartOpen(false)}
            onStarted={(call) => {
              setStartOpen(false);
              void openDetail(call.id);
              void load();
            }}
          />
        ) : null}
      </AnimatePresence>
    </div>
  );
}

function StartCallModal({
  vendors,
  preselectVendor,
  onClose,
  onStarted,
}: {
  vendors: Vendor[];
  preselectVendor: string | null;
  onClose: () => void;
  onStarted: (call: CallSession) => void;
}) {
  const { toast } = useToast();
  const [vendorId, setVendorId] = React.useState(preselectVendor ?? vendors[0]?.id ?? '');
  const [context, setContext] = React.useState('');
  const [starting, setStarting] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (preselectVendor) setVendorId(preselectVendor);
  }, [preselectVendor]);

  const submit = React.useCallback(async () => {
    if (!vendorId) return;
    setStarting(true);
    setError(null);
    try {
      const call = await api.startCall({ vendor_id: vendorId, context: context.trim() || null });
      toast(`AI call with ${call.vendor_name} started`, { variant: 'success' });
      onStarted(call);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setStarting(false);
    }
  }, [vendorId, context, onStarted, toast]);

  return (
    <motion.div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
    >
      <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={onClose} aria-hidden />
      <motion.div
        initial={{ opacity: 0, scale: 0.97, y: 12 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        exit={{ opacity: 0, scale: 0.97, y: 12 }}
        transition={{ duration: 0.2, ease: [0.32, 0.72, 0, 1] }}
        className="relative w-full max-w-lg rounded-card border border-border bg-surface p-6 shadow-2xl"
      >
        <div className="mb-5 flex items-start justify-between">
          <div>
            <h2 className="text-card-title">Start AI call</h2>
            <p className="mt-1 text-[12px] text-ink-muted">
              The agent will open with a generated script and record the conversation.
            </p>
          </div>
          <button type="button" onClick={onClose} className="rounded-control p-1.5 text-ink-muted hover:bg-surface-2 hover:text-ink" aria-label="Close">
            <X size={16} />
          </button>
        </div>

        {vendors.length === 0 ? (
          <EmptyState icon={Phone} title="No vendors available" description="Add a vendor first to start a call." />
        ) : (
          <>
            <div className="space-y-4">
              <div>
                <label className="vnd-label mb-1.5 block" htmlFor="call-vendor">
                  Vendor
                </label>
                <select
                  id="call-vendor"
                  value={vendorId}
                  onChange={(e) => setVendorId(e.target.value)}
                  className="vnd-select w-full"
                >
                  {vendors.map((vendor) => (
                    <option key={vendor.id} value={vendor.id}>
                      {vendor.company_name} — ★ {vendor.rating.toFixed(1)}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="vnd-label mb-1.5 block" htmlFor="call-context">
                  Context <span className="font-normal text-ink-muted">(optional)</span>
                </label>
                <textarea
                  id="call-context"
                  value={context}
                  onChange={(e) => setContext(e.target.value)}
                  rows={3}
                  placeholder="Tell the agent what to negotiate for, e.g. ‘bulk order of 500 units, ask for 10% discount’"
                  className="vnd-textarea"
                />
              </div>
              {error ? (
                <div className="rounded-control border border-danger/30 bg-danger/10 px-3 py-2 text-[12px] text-danger">
                  {error}
                </div>
              ) : null}
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <button type="button" onClick={onClose} className="vnd-btn-secondary h-9">
                Cancel
              </button>
              <button type="button" onClick={() => void submit()} disabled={starting} className="vnd-btn-primary h-9">
                {starting ? <Loader2 size={14} className="animate-spin" aria-hidden /> : <Phone size={14} aria-hidden />}
                {starting ? 'Starting…' : 'Start call'}
              </button>
            </div>
          </>
        )}
      </motion.div>
    </motion.div>
  );
}
