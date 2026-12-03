'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import {
  ArrowUpRight,
  Building2,
  CheckCircle2,
  Clock,
  PhoneCall,
  PhoneForwarded,
  Plus,
  Receipt,
  Users,
} from 'lucide-react';
import { KpiCard } from '@/components/dashboard/KpiCard';
import { ProviderBanner } from '@/components/voice/ProviderBanner';
import { BuyerDecisionPill, CallStatusPill, CampaignStatusPill } from '@/components/voice/StatusBits';
import { usePolling } from '@/components/voice/usePolling';
import {
  Button,
  CardSkeleton,
  EmptyState,
  ErrorBanner,
  PageHeader,
  SectionCard,
  StatusPill,
  TableSkeleton,
} from '@/components/ui/primitives';
import { api } from '@/lib/api';
import { formatDateTime, formatMoney, relativeTime } from '@/lib/format';
import { isActiveCallStatus, secondsUntil } from '@/lib/voice';
import { useSession } from '@/lib/useSession';
import type { VoiceCall, VoiceCampaign, VoiceDashboard } from '@/types/voice';

const KPI_ICONS = {
  campaigns: PhoneCall,
  active_calls: PhoneCall,
  completed_calls: CheckCircle2,
  vendors_contacted: Building2,
  quotations: Receipt,
  buyer_approvals: Users,
  callbacks_required: PhoneForwarded,
} as const;

const KPI_TONES = {
  campaigns: 'neutral',
  active_calls: 'accent',
  completed_calls: 'success',
  vendors_contacted: 'neutral',
  quotations: 'neutral',
  buyer_approvals: 'success',
  callbacks_required: 'warning',
} as const;

export default function VoiceOverviewPage() {
  const { user, org } = useSession();
  const [dashboard, setDashboard] = useState<VoiceDashboard | null>(null);
  const [campaigns, setCampaigns] = useState<VoiceCampaign[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true);
    setError(null);
    try {
      const [dashboardRes, campaignsRes] = await Promise.all([
        api.voice.dashboard(),
        api.voice.listCampaigns({ limit: 20 }),
      ]);
      setDashboard(dashboardRes);
      setCampaigns(campaignsRes.items);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const hasActive = (dashboard?.recent_calls ?? []).some((call) => isActiveCallStatus(call.status));
  usePolling(() => load(true), hasActive ? 6000 : null);

  const currency = org?.currency ?? 'INR';
  const canAct = Boolean(user && ['ADMIN', 'BUYER'].includes(user.role));
  const config = dashboard?.config;

  return (
    <>
      <PageHeader
        eyebrow="AI voice procurement"
        title="Voice campaigns"
        description="The AI calls vendors, captures a structured quotation, keeps the vendor on hold on a bridge, then calls you. You are connected only after you approve."
        actions={
          canAct && config?.enabled ? (
            <Link href="/voice/new" className="vnd-btn-primary">
              <Plus size={15} aria-hidden />
              New campaign
            </Link>
          ) : null
        }
      />

      {error ? <ErrorBanner message={error} onRetry={() => void load()} /> : null}

      {config ? <ProviderBanner config={config} /> : null}

      {loading && !dashboard ? (
        <div className="mt-4 space-y-4">
          <CardSkeleton />
          <TableSkeleton />
        </div>
      ) : dashboard ? (
        <>
          <div className="mt-4 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {dashboard.kpis.map((kpi) => (
              <KpiCard
                key={kpi.key}
                label={kpi.label}
                value={String(kpi.value)}
                icon={KPI_ICONS[kpi.key as keyof typeof KPI_ICONS] ?? PhoneCall}
                tone={KPI_TONES[kpi.key as keyof typeof KPI_TONES] ?? 'neutral'}
              />
            ))}
          </div>

          <div className="mt-4 grid gap-4 lg:grid-cols-3">
            <SectionCard
              title="Campaigns"
              description="One campaign per RFQ. Nothing is dialled until you start it."
              className="lg:col-span-2"
              bodyClassName="p-0"
            >
              {campaigns.length === 0 ? (
                <div className="p-5">
                  <EmptyState
                    icon={PhoneCall}
                    title="No voice campaigns yet"
                    description="Pick an RFQ, choose which vendors may be called, and start the campaign when you are ready."
                    action={
                      canAct && config?.enabled ? (
                        <Link href="/voice/new" className="vnd-btn-primary">
                          <Plus size={15} aria-hidden />
                          New campaign
                        </Link>
                      ) : null
                    }
                  />
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="vnd-table">
                    <thead>
                      <tr>
                        <th>RFQ</th>
                        <th>Status</th>
                        <th className="num">Vendors</th>
                        <th className="num">Target unit price</th>
                        <th>Buyer number</th>
                        <th>Created</th>
                        <th aria-label="Open" />
                      </tr>
                    </thead>
                    <tbody>
                      {campaigns.map((campaign) => (
                        <tr key={campaign.id}>
                          <td>
                            <Link
                              href={`/rfqs/${campaign.rfq_id}`}
                              className="vnd-num text-[13px] text-accent hover:underline"
                            >
                              {campaign.rfq_id.slice(0, 8)}…
                            </Link>
                          </td>
                          <td>
                            <CampaignStatusPill status={campaign.status} />
                          </td>
                          <td className="num vnd-num text-[13px]">{campaign.vendors.length}</td>
                          <td className="num vnd-num text-[13px]">
                            {campaign.target_unit_price
                              ? formatMoney(Number(campaign.target_unit_price), currency, { decimals: 2 })
                              : '—'}
                          </td>
                          <td className="vnd-num text-[12px] text-ink-secondary">
                            {campaign.buyer_phone_masked ?? '—'}
                            {campaign.buyer_phone_verified ? '' : ' (unverified)'}
                          </td>
                          <td className="text-[12px] text-ink-secondary">{relativeTime(campaign.created_at)}</td>
                          <td className="text-right">
                            <Link href={`/voice/campaigns/${campaign.id}`} className="vnd-btn-ghost h-7 px-2">
                              Open
                              <ArrowUpRight size={13} aria-hidden />
                            </Link>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </SectionCard>

            <SectionCard title="Call states" description="Real rows only — never a placeholder count.">
              <ul className="space-y-1.5">
                {Object.entries(dashboard.status_counts).map(([status, count]) => (
                  <li key={status} className="flex items-center justify-between gap-2">
                    <CallStatusPill status={status as VoiceCall['status']} />
                    <span className="vnd-num text-[13px] text-ink">{count}</span>
                  </li>
                ))}
              </ul>
            </SectionCard>
          </div>

          <SectionCard
            title="Recent calls"
            description="Every call shows its real state. A vendor on hold is still connected to the bridge."
            className="mt-4"
            bodyClassName="p-0"
          >
            {dashboard.recent_calls.length === 0 ? (
              <div className="p-5">
                <EmptyState icon={Clock} title="No calls yet" description="Calls appear here as soon as a campaign starts." />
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
                      <th>Started</th>
                      <th aria-label="Open" />
                    </tr>
                  </thead>
                  <tbody>
                    {dashboard.recent_calls.map((call) => {
                      const holdLeft = secondsUntil(call.hold_deadline_at);
                      return (
                        <tr key={call.id}>
                          <td>
                            <span className="text-[13px] font-medium text-ink">{call.vendor_name ?? 'Vendor'}</span>
                            <span className="vnd-num ml-2 text-[12px] text-ink-muted">{call.vendor_phone_masked}</span>
                            {call.is_simulated ? (
                              <StatusPill label="Simulated" tone="warning" className="ml-2" />
                            ) : null}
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
                          <td className="text-[12px] text-ink-secondary">{formatDateTime(call.created_at)}</td>
                          <td className="text-right">
                            <Link href={`/voice/calls/${call.id}`} className="vnd-btn-ghost h-7 px-2">
                              Open
                              <ArrowUpRight size={13} aria-hidden />
                            </Link>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </SectionCard>

          {canAct ? (
            <div className="mt-4 flex justify-end">
              <Button variant="ghost" onClick={() => void load()}>
                Refresh
              </Button>
            </div>
          ) : null}
        </>
      ) : null}
    </>
  );
}
