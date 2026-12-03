'use client';

import { Check, Circle, PhoneCall, XCircle } from 'lucide-react';
import { StatusPill } from '@/components/ui/primitives';
import { cn } from '@/lib/cn';
import {
  BUYER_DECISION_LABELS,
  BUYER_DECISION_TONES,
  CALL_STAGES,
  CALL_STATUS_LABELS,
  CALL_STATUS_TONES,
  CAMPAIGN_STATUS_LABELS,
  CAMPAIGN_STATUS_TONES,
  callStageIndex,
  isTerminalCallStatus,
} from '@/lib/voice';
import type { VoiceBuyerDecision, VoiceCallStatus, VoiceCampaignStatus } from '@/types/voice';

export function CallStatusPill({ status, className }: { status: VoiceCallStatus; className?: string }) {
  return (
    <StatusPill label={CALL_STATUS_LABELS[status] ?? status} tone={CALL_STATUS_TONES[status] ?? 'neutral'} className={className} />
  );
}

export function CampaignStatusPill({ status }: { status: VoiceCampaignStatus }) {
  return <StatusPill label={CAMPAIGN_STATUS_LABELS[status] ?? status} tone={CAMPAIGN_STATUS_TONES[status] ?? 'neutral'} />;
}

export function BuyerDecisionPill({ decision }: { decision: VoiceBuyerDecision }) {
  return <StatusPill label={BUYER_DECISION_LABELS[decision] ?? decision} tone={BUYER_DECISION_TONES[decision] ?? 'neutral'} />;
}

/**
 * The five stages of a call. Stages already passed are ticked; the current one is
 * highlighted; terminal states show the outcome instead of a stage.
 */
export function CallStepper({ status }: { status: VoiceCallStatus }) {
  const terminal = isTerminalCallStatus(status);
  const current = callStageIndex(status);

  return (
    <ol className="grid gap-2 sm:grid-cols-5" aria-label="Call progress">
      {CALL_STAGES.map((stage, index) => {
        const done = terminal ? status === 'COMPLETED' : index < current;
        const active = !terminal && index === current;
        return (
          <li
            key={stage.key}
            className={cn(
              'flex items-center gap-2 rounded-control border px-3 py-2 text-[12px]',
              active
                ? 'border-accent/40 bg-accent-soft text-accent'
                : done
                  ? 'border-success-border bg-success-soft text-success'
                  : 'border-border bg-canvas text-ink-muted',
            )}
            aria-current={active ? 'step' : undefined}
          >
            {done ? (
              <Check size={14} aria-hidden />
            ) : active ? (
              <PhoneCall size={14} className="animate-pulse" aria-hidden />
            ) : (
              <Circle size={14} aria-hidden />
            )}
            <span className="truncate font-medium">{stage.label}</span>
          </li>
        );
      })}
      {terminal ? (
        <li
          className={cn(
            'flex items-center gap-2 rounded-control border px-3 py-2 text-[12px] sm:col-span-5',
            status === 'COMPLETED'
              ? 'border-success-border bg-success-soft text-success'
              : status === 'FAILED'
                ? 'border-danger-border bg-danger-soft text-danger'
                : 'border-warning-border bg-warning-soft text-warning',
          )}
        >
          {status === 'COMPLETED' ? <Check size={14} aria-hidden /> : <XCircle size={14} aria-hidden />}
          <span className="font-medium">{CALL_STATUS_LABELS[status]}</span>
        </li>
      ) : null}
    </ol>
  );
}
