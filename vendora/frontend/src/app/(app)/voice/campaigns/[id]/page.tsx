'use client';

import { use, useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  ArrowLeft,
  ArrowUpRight,
  Ban,
  Pause,
  PhoneCall,
  Play,
  Sparkles,
} from 'lucide-react';
import { ComparisonPanel } from '@/components/voice/ComparisonPanel';
import { DiscoveryTable } from '@/components/voice/DiscoveryTable';
import { PhoneVerification } from '@/components/voice/PhoneVerification';
import { BuyerDecisionPill, CallStatusPill, CampaignStatusPill } from '@/components/voice/StatusBits';
import { usePolling } from '@/components/voice/usePolling';
import {
  Button,
  EmptyState,
  ErrorBanner,
  Field,
  Modal,
  PageHeader,
  SectionCard,
  Skeleton,
  StatusPill,
  Tabs,
} from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api, ApiError } from '@/lib/api';
import { formatDate, formatDateTime, formatMoney } from '@/lib/format';
import { BUYER_DECISION_LABELS, DEMO_BUYER_REPLY, DEMO_VENDOR_SCRIPT, isActiveCallStatus, secondsUntil } from '@/lib/voice';
import { useSession } from '@/lib/useSession';
import type { VoiceCall, VoiceCampaignDetail, VoiceConfig, VoiceRfqSummary } from '@/types/voice';

type CampaignTab = 'calls' | 'vendors' | 'comparison' | 'summary';

export default function VoiceCampaignDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const { toast } = useToast();
  const { user, org, refresh: refreshSession } = useSession();

  const [campaign, setCampaign] = useState<VoiceCampaignDetail | null>(null);
  const [config, setConfig] = useState<VoiceConfig | null>(null);
  const [summary, setSummary] = useState<VoiceRfqSummary | null>(null);
  const [tab, setTab] = useState<CampaignTab>('calls');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [startOpen, setStartOpen] = useState(false);
  const [authorised, setAuthorised] = useState(false);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [cancelReason, setCancelReason] = useState('');

  const load = useCallback(
    async (quiet = false) => {
      if (!quiet) setLoading(true);
      setError(null);
      try {
        const detail = await api.voice.getCampaign(id);
        setCampaign(detail);
        if (!quiet) {
          const [configRes, summaryRes] = await Promise.all([
            api.voice.config().catch(() => null),
            api.voice.rfqSummary(detail.rfq_id).catch(() => null),
          ]);
          setConfig(configRes);
          setSummary(summaryRes);
        }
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

  const hasActive = (campaign?.calls ?? []).some((call) => isActiveCallStatus(call.status));
  usePolling(() => load(true), hasActive ? 5000 : null);

  const canAct = Boolean(user && ['ADMIN', 'BUYER'].includes(user.role));
  const currency = org?.currency ?? 'INR';

  async function run(action: string, fn: () => Promise<unknown>, success: string) {
    setBusy(action);
    try {
      await fn();
      toast(success, { variant: 'success' });
      await load(true);
    } catch (err) {
      const apiError = err as ApiError;
      toast('Action failed', { variant: 'error', description: apiError.message });
    } finally {
      setBusy(null);
    }
  }

  async function start() {
    await run('start', () => api.voice.startCampaign(id, true), 'Campaign started — the AI is dialling the vendors.');
    setStartOpen(false);
    setAuthorised(false);
  }

  async function simulate(call: VoiceCall) {
    await run(`simulate-${call.id}`, () => api.voice.simulateCall(call.id, { vendor_script: DEMO_VENDOR_SCRIPT, buyer_reply: DEMO_BUYER_REPLY }), `Simulated call to ${call.vendor_name ?? 'vendor'}`);
  }

  if (loading && !campaign) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-72" />
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }
  if (!campaign) {
    return (
      <>
        <PageHeader title="Voice campaign" />
        <ErrorBanner message={error ?? 'Campaign not found.'} onRetry={() => void load()} />
      </>
    );
  }

  const startable = ['DRAFT', 'READY', 'PAUSED'].includes(campaign.status);

  return (
    <>
      <PageHeader
        eyebrow="AI voice campaign"
        title={campaign.rfq.title}
        description={`${campaign.rfq.rfq_code} · ${campaign.rfq.item_name} · ${campaign.rfq.quantity} ${campaign.rfq.unit}`}
        actions={
          <>
            <button type="button" className="vnd-btn-secondary" onClick={() => router.push('/voice')}>
              <ArrowLeft size={15} aria-hidden />
              All campaigns
            </button>
            {canAct && startable ? (
              <Button icon={Play} onClick={() => setStartOpen(true)}>
                {campaign.status === 'PAUSED' ? 'Resume' : 'Start calling'}
              </Button>
            ) : null}
            {canAct && campaign.status === 'RUNNING' ? (
              <Button
                variant="secondary"
                icon={Pause}
                loading={busy === 'pause'}
                onClick={() => void run('pause', () => api.voice.pauseCampaign(id), 'Campaign paused')}
              >
                Pause
              </Button>
            ) : null}
            {canAct && !['COMPLETED', 'CANCELLED'].includes(campaign.status) ? (
              <Button variant="danger" icon={Ban} onClick={() => setCancelOpen(true)}>
                Cancel
              </Button>
            ) : null}
          </>
        }
      />

      {error ? <ErrorBanner message={error} onRetry={() => void load()} /> : null}

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <CampaignStatusPill status={campaign.status} />
        <StatusPill label={`${campaign.calls.length} call${campaign.calls.length === 1 ? '' : 's'}`} tone="neutral" />
        <StatusPill label={`${campaign.vendors.length} vendors selected`} tone="neutral" />
        {campaign.target_unit_price ? (
          <StatusPill
            label={`Target ${formatMoney(Number(campaign.target_unit_price), currency, { decimals: 2 })} / unit`}
            tone="accent"
          />
        ) : null}
        <span className="text-[12px] text-ink-secondary">
          Buyer {campaign.buyer_phone_masked ?? '—'} {campaign.buyer_phone_verified ? '(verified)' : '(not verified)'} · created{' '}
          {formatDateTime(campaign.created_at)}
        </span>
      </div>

      {canAct && !campaign.buyer_phone_verified && startable ? (
        <div className="mb-4">
          <PhoneVerification
            verified={Boolean(user?.phone_verified_at)}
            phoneMasked={user?.phone_masked ?? null}
            onVerified={async () => {
              await refreshSession();
              await load(true);
            }}
          />
        </div>
      ) : null}

      <Tabs<CampaignTab>
        value={tab}
        onChange={setTab}
        tabs={[
          { value: 'calls', label: 'Calls', count: campaign.calls.length },
          { value: 'vendors', label: 'Vendors', count: campaign.vendors.length },
          { value: 'comparison', label: 'Comparison' },
          { value: 'summary', label: 'Summary' },
        ]}
      />

      <div className="mt-4">
        {tab === 'calls' ? (
          <SectionCard
            title="Calls"
            description="A vendor on hold is still connected to the bridge while the buyer is dialled."
            bodyClassName="p-0"
          >
            {campaign.calls.length === 0 ? (
              <div className="p-5">
                <EmptyState
                  icon={PhoneCall}
                  title="No calls yet"
                  description="Calls are created when the campaign starts."
                />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="vnd-table">
                  <thead>
                    <tr>
                      <th>Vendor</th>
                      <th>State</th>
                      <th>Buyer decision</th>
                      <th>Hold</th>
                      <th>Attempt</th>
                      <th aria-label="Actions" />
                    </tr>
                  </thead>
                  <tbody>
                    {campaign.calls.map((call) => {
                      const holdLeft = secondsUntil(call.hold_deadline_at);
                      return (
                        <tr key={call.id}>
                          <td>
                            <span className="text-[13px] font-medium text-ink">{call.vendor_name ?? 'Vendor'}</span>
                            <span className="vnd-num ml-2 text-[12px] text-ink-muted">{call.vendor_phone_masked}</span>
                            {call.is_simulated ? <StatusPill label="Simulated" tone="warning" className="ml-2" /> : null}
                          </td>
                          <td>
                            <CallStatusPill status={call.status} />
                          </td>
                          <td>
                            <BuyerDecisionPill decision={call.buyer_decision} />
                          </td>
                          <td className="vnd-num text-[12px] text-ink-secondary">
                            {call.status === 'WAITING_FOR_BUYER' && holdLeft !== null ? `${holdLeft}s left` : '—'}
                          </td>
                          <td className="vnd-num text-[12px] text-ink-secondary">
                            {call.attempt_number} / {call.max_attempts}
                          </td>
                          <td className="text-right">
                            <div className="inline-flex items-center gap-1">
                              {canAct && config?.is_mock && ['PENDING', 'INITIATING', 'RINGING_VENDOR'].includes(call.status) ? (
                                <Button
                                  variant="ghost"
                                  icon={Sparkles}
                                  className="h-7 px-2"
                                  loading={busy === `simulate-${call.id}`}
                                  onClick={() => void simulate(call)}
                                >
                                  Simulate
                                </Button>
                              ) : null}
                              <Link href={`/voice/calls/${call.id}`} className="vnd-btn-ghost h-7 px-2">
                                Open
                                <ArrowUpRight size={13} aria-hidden />
                              </Link>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </SectionCard>
        ) : null}

        {tab === 'vendors' ? (
          <SectionCard title="Vendors selected for this campaign" description="The discovery snapshot taken before any call.">
            <DiscoveryTable vendors={campaign.vendors} selected={campaign.vendors.map((vendor) => vendor.vendor_id)} />
          </SectionCard>
        ) : null}

        {tab === 'comparison' ? (
          <SectionCard title="Voice quotation comparison" description="Decision support for this RFQ. The buyer decides.">
            <ComparisonPanel rfqId={campaign.rfq_id} currency={currency} />
          </SectionCard>
        ) : null}

        {tab === 'summary' ? (
          <SectionCard
            title="Procurement summary"
            description="Per call: quotation, negotiation, buyer decision and conference outcome."
          >
            {!summary || summary.calls.length === 0 ? (
              <p className="text-[13px] text-ink-secondary">No calls on this RFQ yet.</p>
            ) : (
              <div className="space-y-4">
                {summary.calls.map((item, index) => (
                  <div key={`${item.vendor?.id ?? index}`} className="rounded-control border border-border p-4">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[14px] font-semibold text-ink">{item.vendor?.company_name ?? 'Vendor'}</span>
                      {item.call ? <StatusPill label={item.call.status} tone="neutral" /> : null}
                      {item.call?.is_simulated ? <StatusPill label="Simulated" tone="warning" /> : null}
                      <StatusPill
                        label={`Buyer: ${BUYER_DECISION_LABELS[(item.buyer?.decision ?? 'PENDING') as keyof typeof BUYER_DECISION_LABELS] ?? item.buyer?.decision}`}
                        tone={item.buyer?.approved_conference_join ? 'success' : 'neutral'}
                      />
                    </div>
                    <dl className="mt-3 grid gap-3 text-[12px] sm:grid-cols-2 lg:grid-cols-4">
                      <div>
                        <dt className="vnd-label">Outcome</dt>
                        <dd className="mt-0.5 text-[13px] text-ink">{item.call?.outcome ?? '—'}</dd>
                      </div>
                      <div>
                        <dt className="vnd-label">Transcript</dt>
                        <dd className="vnd-num mt-0.5 text-[13px] text-ink">{item.transcript?.utterances ?? 0} lines</dd>
                      </div>
                      <div>
                        <dt className="vnd-label">Conference</dt>
                        <dd className="mt-0.5 text-[13px] text-ink">{item.conference?.status ?? '—'}</dd>
                      </div>
                      <div>
                        <dt className="vnd-label">Purchase order</dt>
                        <dd className="mt-0.5 text-[13px] text-ink">
                          {item.purchase_order?.created ? 'Created' : 'Not created — voice never raises a PO'}
                        </dd>
                      </div>
                    </dl>
                    {item.purchase_order?.note ? (
                      <p className="mt-2 text-[12px] text-ink-secondary">{item.purchase_order.note}</p>
                    ) : null}
                  </div>
                ))}
                <p className="text-[12px] text-ink-secondary">
                  Purchase orders created by voice: <strong className="font-medium text-ink">0</strong>. A PO always goes
                  through the existing approval workflow.
                </p>
              </div>
            )}
          </SectionCard>
        ) : null}
      </div>

      <Modal
        open={startOpen}
        onClose={() => setStartOpen(false)}
        title="Start calling?"
        description="This is the authorisation to dial. The AI will call the selected vendors on their registered numbers."
        footer={
          <>
            <Button variant="secondary" onClick={() => setStartOpen(false)}>
              Not yet
            </Button>
            <Button icon={PhoneCall} onClick={() => void start()} loading={busy === 'start'} disabled={!authorised}>
              Start calling
            </Button>
          </>
        }
      >
        <div className="space-y-3 text-[13px] text-ink-secondary">
          <p>
            {campaign.vendors.length} vendor{campaign.vendors.length === 1 ? '' : 's'} will be called. Each call opens with
            an AI disclosure and asks for consent before recording. After a quotation is captured the vendor is placed on
            hold on a bridge and you are called on {campaign.buyer_phone_masked ?? 'your verified number'}. You are
            connected only if you approve.
          </p>
          <p>Deadline on the RFQ: {formatDate(campaign.rfq.deadline)}.</p>
          <label className="flex items-start gap-2 text-[13px] text-ink">
            <input
              type="checkbox"
              className="mt-0.5 h-4 w-4 rounded border-border accent-accent"
              checked={authorised}
              onChange={(event) => setAuthorised(event.target.checked)}
            />
            <span>I authorise the AI to place these calls.</span>
          </label>
        </div>
      </Modal>

      <Modal
        open={cancelOpen}
        onClose={() => setCancelOpen(false)}
        title="Cancel campaign?"
        description="No new calls will be placed. Calls already in progress finish on their own."
        footer={
          <>
            <Button variant="secondary" onClick={() => setCancelOpen(false)}>
              Keep campaign
            </Button>
            <Button
              variant="danger"
              loading={busy === 'cancel'}
              onClick={() =>
                void run('cancel', () => api.voice.cancelCampaign(id, cancelReason.trim() || undefined), 'Campaign cancelled').then(
                  () => setCancelOpen(false),
                )
              }
            >
              Cancel campaign
            </Button>
          </>
        }
      >
        <Field label="Reason" htmlFor="cancel-reason">
          <input
            id="cancel-reason"
            className="vnd-input"
            value={cancelReason}
            onChange={(event) => setCancelReason(event.target.value)}
            maxLength={500}
            placeholder="Requirement changed"
          />
        </Field>
      </Modal>
    </>
  );
}
