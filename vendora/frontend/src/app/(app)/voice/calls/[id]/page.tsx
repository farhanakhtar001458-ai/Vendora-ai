'use client';

import { use, useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  ArrowLeft,
  Check,
  Clock,
  Pause,
  PhoneCall,
  PhoneOff,
  Play,
  RotateCcw,
  Sparkles,
  X,
} from 'lucide-react';
import { ConferencePanel } from '@/components/voice/ConferencePanel';
import { ManualNegotiationForm } from '@/components/voice/ManualNegotiationForm';
import { QuotationCard } from '@/components/voice/QuotationCard';
import { BuyerDecisionPill, CallStatusPill, CallStepper } from '@/components/voice/StatusBits';
import { TranscriptPanel } from '@/components/voice/TranscriptPanel';
import { usePolling } from '@/components/voice/usePolling';
import {
  Button,
  EmptyState,
  ErrorBanner,
  Field,
  PageHeader,
  SectionCard,
  Skeleton,
  StatusPill,
} from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api, ApiError } from '@/lib/api';
import { cn } from '@/lib/cn';
import { formatDateTime, formatMoney } from '@/lib/format';
import {
  CALL_STATUS_LABELS,
  DEMO_BUYER_REPLY,
  DEMO_VENDOR_SCRIPT,
  formatDuration,
  isActiveCallStatus,
  NEGOTIATION_EVENT_LABELS,
  secondsUntil,
} from '@/lib/voice';
import { useSession } from '@/lib/useSession';
import type { TranscriptLine, VoiceCall, VoiceConfig, VoiceQuotation } from '@/types/voice';

export default function VoiceCallDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const { toast } = useToast();
  const { user, org } = useSession();

  const [call, setCall] = useState<VoiceCall | null>(null);
  const [config, setConfig] = useState<VoiceConfig | null>(null);
  const [transcript, setTranscript] = useState<TranscriptLine[]>([]);
  const [quotation, setQuotation] = useState<VoiceQuotation | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [notes, setNotes] = useState('');

  const load = useCallback(
    async (quiet = false) => {
      if (!quiet) setLoading(true);
      setError(null);
      try {
        const callRes = await api.voice.getCall(id);
        setCall(callRes);
        const [transcriptRes, quotationRes] = await Promise.all([
          api.voice.transcript(id).catch(() => ({ items: [], total: 0 })),
          api.voice.quotation(id).catch(() => ({ quotation: null })),
        ]);
        setTranscript(transcriptRes.items);
        setQuotation(quotationRes.quotation);
        if (!quiet) setConfig(await api.voice.config().catch(() => null));
      } catch (err) {
        setError((err as Error).message);
      } finally {
        setLoading(false);
      }
    },
    [id],
  );

  useEffect(() => {
    void load();
  }, [load]);

  const active = call ? isActiveCallStatus(call.status) : false;
  usePolling(() => load(true), active ? 4000 : null);

  const canAct = Boolean(user && ['ADMIN', 'BUYER'].includes(user.role));
  const currency = org?.currency ?? 'INR';

  async function run(action: string, fn: () => Promise<unknown>, success: string) {
    setBusy(action);
    try {
      await fn();
      toast(success, { variant: 'success' });
      await load(true);
    } catch (err) {
      toast('Action failed', { variant: 'error', description: (err as ApiError).message });
    } finally {
      setBusy(null);
    }
  }

  if (loading && !call) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-72" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }
  if (!call) {
    return (
      <>
        <PageHeader title="Voice call" />
        <ErrorBanner message={error ?? 'Call not found.'} onRetry={() => void load()} />
      </>
    );
  }

  const holdLeft = secondsUntil(call.hold_deadline_at);
  const decisionOpen = canAct && ['WAITING_FOR_BUYER', 'CALLING_BUYER'].includes(call.status);
  const canPause = canAct && ['VENDOR_CONNECTED', 'AI_NEGOTIATING', 'WAITING_FOR_BUYER'].includes(call.status);
  const canResume = canAct && call.status === 'WAITING_FOR_BUYER';
  const canRetry = canAct && ['FAILED', 'CALLBACK_REQUIRED'].includes(call.status) && call.attempt_number < call.max_attempts;
  const canSimulate = canAct && Boolean(config?.is_mock) && ['PENDING', 'INITIATING', 'RINGING_VENDOR'].includes(call.status);
  const negotiationEvents = call.negotiation_outcome?.events ?? [];

  return (
    <>
      <PageHeader
        eyebrow="Voice call"
        title={call.vendor_name ?? 'Vendor'}
        description={`${call.vendor_phone_masked ?? '—'} · attempt ${call.attempt_number} of ${call.max_attempts} · provider ${call.provider}`}
        actions={
          <>
            <button type="button" className="vnd-btn-secondary" onClick={() => router.push(`/voice/campaigns/${call.campaign_id}`)}>
              <ArrowLeft size={15} aria-hidden />
              Campaign
            </button>
            {canPause ? (
              <Button
                variant="secondary"
                icon={Pause}
                loading={busy === 'pause'}
                onClick={() => void run('pause', () => api.voice.pauseCall(id), 'Vendor held; the buyer call is deferred.')}
              >
                Hold &amp; defer buyer call
              </Button>
            ) : null}
            {canResume ? (
              <Button
                variant="secondary"
                icon={Play}
                loading={busy === 'resume'}
                onClick={() => void run('resume', () => api.voice.resumeCall(id), 'Buyer call queued — the vendor stays on hold.')}
              >
                Call buyer now
              </Button>
            ) : null}
            {canRetry ? (
              <Button
                variant="secondary"
                icon={RotateCcw}
                loading={busy === 'retry'}
                onClick={() => void run('retry', () => api.voice.retryCall(id), 'Retry queued')}
              >
                Retry
              </Button>
            ) : null}
            {canSimulate ? (
              <Button
                icon={Sparkles}
                loading={busy === 'simulate'}
                onClick={() => void run('simulate', () => api.voice.simulateCall(id, { vendor_script: DEMO_VENDOR_SCRIPT, buyer_reply: DEMO_BUYER_REPLY }), 'Simulated call completed')}
              >
                Simulate call
              </Button>
            ) : null}
          </>
        }
      />

      {error ? <ErrorBanner message={error} onRetry={() => void load()} /> : null}

      <div className="mb-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <CallStatusPill status={call.status} />
          <BuyerDecisionPill decision={call.buyer_decision} />
          {call.is_simulated ? <StatusPill label="Simulated — no real call" tone="warning" /> : null}
          <StatusPill label={`Recording consent: ${call.recording_consent}`} tone="neutral" />
          {call.status === 'WAITING_FOR_BUYER' && holdLeft !== null ? (
            <span className="vnd-num inline-flex items-center gap-1 text-[12px] text-warning">
              <Clock size={13} aria-hidden />
              vendor holds for {holdLeft}s more
            </span>
          ) : null}
        </div>
        <CallStepper status={call.status} />
        {call.failure_reason ? (
          <p className="text-[13px] text-danger">
            {CALL_STATUS_LABELS[call.status]}: {call.failure_reason}
            {call.failure_code ? <span className="vnd-num ml-1 text-[11px]">({call.failure_code})</span> : null}
          </p>
        ) : null}
      </div>

      {decisionOpen ? (
        <SectionCard
          title="Buyer decision"
          description="The vendor is on hold on the bridge. Approving queues the call to your verified number — the vendor is never disconnected."
          className="mb-4 border-accent/30"
        >
          <div className="space-y-3">
            <Field label="Notes (optional)" htmlFor="decision-notes">
              <input
                id="decision-notes"
                className="vnd-input"
                value={notes}
                onChange={(event) => setNotes(event.target.value)}
                maxLength={1000}
                placeholder="Ask about the delivery schedule"
              />
            </Field>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                icon={Check}
                loading={busy === 'approve'}
                onClick={() =>
                  void run('approve', () => api.voice.buyerDecision(id, 'APPROVED', notes.trim() || undefined), 'Approved — calling you now.')
                }
              >
                Approve &amp; call me
              </Button>
              <Button
                variant="secondary"
                icon={Clock}
                loading={busy === 'later'}
                onClick={() =>
                  void run('later', () => api.voice.buyerDecision(id, 'CALL_LATER', notes.trim() || undefined), 'Callback requested — the vendor was told.')
                }
              >
                Call later
              </Button>
              <Button
                variant="danger"
                icon={X}
                loading={busy === 'decline'}
                onClick={() =>
                  void run('decline', () => api.voice.buyerDecision(id, 'DECLINED', notes.trim() || undefined), 'Declined — the vendor was released with an explanation.')
                }
              >
                Decline
              </Button>
            </div>
          </div>
        </SectionCard>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <SectionCard
            title="Structured quotation"
            description="What the vendor stated on the call. Nothing is inferred and nothing missing is shown as zero."
          >
            {quotation ? (
              <QuotationCard
                quotation={quotation}
                currency={currency}
                canVerify={canAct}
                onUpdated={(updated) => {
                  setQuotation(updated);
                  void load(true);
                }}
              />
            ) : (
              <EmptyState
                icon={PhoneCall}
                title="No quotation captured yet"
                description="Fields appear as the vendor states them. Anything never stated is listed as “Not provided”."
              />
            )}
          </SectionCard>

          <SectionCard title="Transcript" description="Every line is stored with its speaker and language.">
            <TranscriptPanel lines={transcript} />
          </SectionCard>
        </div>

        <div className="space-y-4">
          <SectionCard title="Conference bridge" description="Vendor, buyer and the AI on one bridge.">
            <ConferencePanel call={call} canAct={canAct} onChanged={() => load(true)} />
          </SectionCard>

          <SectionCard title="Negotiation" description="Every agreed change, with who proposed it.">
            {negotiationEvents.length === 0 ? (
              <p className="text-[13px] text-ink-secondary">No negotiation events recorded yet.</p>
            ) : (
              <ol className="space-y-2">
                {negotiationEvents.map((event, index) => (
                  <li key={`${event.at}-${index}`} className="rounded-control border border-border px-3 py-2">
                    <div className="flex items-center justify-between gap-2 text-[12px]">
                      <span className="font-medium text-ink">
                        {NEGOTIATION_EVENT_LABELS[event.type] ?? event.type}
                      </span>
                      <span className="vnd-num text-ink-muted">{formatDateTime(event.at)}</span>
                    </div>
                    <p className="vnd-num mt-1 text-[13px] text-ink">
                      {event.field}: {event.previous ?? '—'} → {event.new ?? '—'}
                    </p>
                    <p className="text-[11px] text-ink-secondary">
                      proposed by {event.proposed_by} · {event.accepted ? 'accepted' : event.accepted === false ? 'not accepted' : 'pending'}
                    </p>
                  </li>
                ))}
              </ol>
            )}
            {call.negotiation_outcome?.final_unit_price ? (
              <p className="mt-3 text-[13px] text-ink">
                Final unit price:{' '}
                <strong className="vnd-num font-semibold">
                  {formatMoney(Number(call.negotiation_outcome.final_unit_price), currency, { decimals: 2 })}
                </strong>
              </p>
            ) : null}
            {canAct && isActiveCallStatus(call.status) ? (
              <div className="mt-4 border-t border-border pt-4">
                <p className="mb-3 text-[12px] font-medium text-ink-secondary">Record a change agreed on the call</p>
                <ManualNegotiationForm
                  callId={id}
                  onRecorded={(updated) => {
                    setQuotation(updated);
                    void load(true);
                  }}
                />
              </div>
            ) : null}
          </SectionCard>

          <SectionCard title="Call record">
            <dl className="space-y-2 text-[12px]">
              <div className="flex justify-between gap-2">
                <dt className="text-ink-secondary">Vendor connected</dt>
                <dd className="vnd-num text-ink">{formatDateTime(call.vendor_connected_at)}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-ink-secondary">Hold started</dt>
                <dd className="vnd-num text-ink">{formatDateTime(call.hold_started_at)}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-ink-secondary">Buyer called</dt>
                <dd className="vnd-num text-ink">{formatDateTime(call.buyer_called_at)}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-ink-secondary">Conference started</dt>
                <dd className="vnd-num text-ink">{formatDateTime(call.conference_started_at)}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-ink-secondary">Ended</dt>
                <dd className="vnd-num text-ink">{formatDateTime(call.ended_at)}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-ink-secondary">Duration</dt>
                <dd className="vnd-num text-ink">{formatDuration(call.duration_seconds)}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-ink-secondary">Outcome</dt>
                <dd className="text-ink">{call.outcome ?? '—'}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-ink-secondary">RFQ</dt>
                <dd>
                  <Link href={`/rfqs/${call.rfq_id}`} className="text-accent hover:underline">
                    Open RFQ
                  </Link>
                </dd>
              </div>
            </dl>
            {call.buyer_decision_notes ? (
              <p className="mt-3 rounded-control bg-canvas px-3 py-2 text-[12px] text-ink-secondary">
                Decision note: {call.buyer_decision_notes}
              </p>
            ) : null}
          </SectionCard>

          {call.procurement_summary?.purchase_order ? (
            <SectionCard title="Purchase order">
              <p className={cn('text-[13px]', call.procurement_summary.purchase_order.created ? 'text-success' : 'text-ink-secondary')}>
                {call.procurement_summary.purchase_order.created ? 'Created' : 'Not created.'}{' '}
                {call.procurement_summary.purchase_order.note}
              </p>
            </SectionCard>
          ) : null}
        </div>
      </div>

      {call.status === 'CANCELLED' ? (
        <p className="mt-4 inline-flex items-center gap-1.5 text-[12px] text-ink-secondary">
          <PhoneOff size={13} aria-hidden />
          This call was cancelled. No further action is taken.
        </p>
      ) : null}
    </>
  );
}
