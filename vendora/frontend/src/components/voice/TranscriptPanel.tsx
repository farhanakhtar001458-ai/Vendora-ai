'use client';

import { Bot, Building2, Info, User } from 'lucide-react';
import { cn } from '@/lib/cn';
import { formatDateTime } from '@/lib/format';
import { PARTICIPANT_LABELS } from '@/lib/voice';
import type { TranscriptLine, VoiceParticipantType } from '@/types/voice';

const SPEAKER_STYLE: Record<VoiceParticipantType, { bubble: string; icon: typeof Bot }> = {
  AI_AGENT: { bubble: 'border-accent/20 bg-accent-soft text-ink', icon: Bot },
  VENDOR: { bubble: 'border-border bg-surface text-ink', icon: Building2 },
  BUYER: { bubble: 'border-success-border bg-success-soft text-ink', icon: User },
  SYSTEM: { bubble: 'border-border bg-canvas text-ink-secondary', icon: Info },
};

/** Read-only transcript. The API writes an audit entry every time it is fetched. */
export function TranscriptPanel({ lines }: { lines: TranscriptLine[] }) {
  if (lines.length === 0) {
    return <p className="text-[13px] text-ink-secondary">No transcript yet. Lines appear as soon as someone speaks.</p>;
  }
  return (
    <ol className="space-y-3" aria-label="Call transcript">
      {lines.map((line) => {
        const style = SPEAKER_STYLE[line.speaker] ?? SPEAKER_STYLE.SYSTEM;
        const Icon = style.icon;
        const isAgent = line.speaker === 'AI_AGENT';
        return (
          <li key={line.id} className={cn('flex gap-2.5', isAgent ? '' : 'flex-row-reverse')}>
            <span
              className={cn(
                'mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-border bg-canvas text-ink-secondary',
                isAgent && 'text-accent',
              )}
              aria-hidden
            >
              <Icon size={14} />
            </span>
            <div className={cn('max-w-[85%] rounded-card border px-3 py-2', style.bubble)}>
              <div className="mb-1 flex flex-wrap items-center gap-2 text-[11px] text-ink-muted">
                <span className="font-medium uppercase tracking-wide">{PARTICIPANT_LABELS[line.speaker] ?? line.speaker}</span>
                <span className="vnd-num">#{line.sequence}</span>
                <span className="vnd-num">{formatDateTime(line.created_at)}</span>
                {line.source === 'SIMULATED' ? <span className="text-warning">simulated</span> : null}
                {line.confidence !== null && line.confidence !== undefined ? (
                  <span className="vnd-num">ASR {Math.round(line.confidence * 100)}%</span>
                ) : null}
              </div>
              <p className="whitespace-pre-wrap text-[13px] leading-6">{line.text}</p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
