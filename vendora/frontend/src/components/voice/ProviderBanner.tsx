'use client';

import { AlertTriangle, CheckCircle2, Info } from 'lucide-react';
import { StatusPill } from '@/components/ui/primitives';
import { cn } from '@/lib/cn';
import type { VoiceConfig } from '@/types/voice';

/** Provider readiness, limits and the calling window. Contains no secrets. */
export function ProviderBanner({ config }: { config: VoiceConfig }) {
  const tone = !config.enabled ? 'neutral' : config.ready ? 'success' : 'warning';
  const Icon = !config.enabled ? Info : config.ready ? CheckCircle2 : AlertTriangle;
  const window = config.calling_window;

  return (
    <div
      className={cn(
        'flex flex-wrap items-start gap-3 rounded-card border px-4 py-3',
        tone === 'success'
          ? 'border-success-border bg-success-soft text-success'
          : tone === 'warning'
            ? 'border-warning-border bg-warning-soft text-warning'
            : 'border-border bg-surface text-ink-secondary',
      )}
    >
      <Icon size={16} className="mt-0.5 shrink-0" aria-hidden />
      <div className="min-w-[240px] flex-1 text-[13px]">
        {!config.enabled ? (
          <p>
            Voice procurement is <strong className="font-medium">disabled</strong> on this deployment. No call can be
            placed until an administrator configures a telephony provider.
          </p>
        ) : config.ready ? (
          <p>
            Provider <strong className="font-medium">{config.provider}</strong> is ready
            {config.is_mock ? ' — calls are simulated in memory and never reach a real number.' : '.'}
          </p>
        ) : (
          <p>
            Provider <strong className="font-medium">{config.provider}</strong> is missing credentials:{' '}
            {config.missing_credentials.join(', ')}. The adapter refuses to dial until they are set.
          </p>
        )}
        <p className="mt-1 text-[12px] opacity-90">
          Calling window {String(window.start_hour).padStart(2, '0')}:00–{String(window.end_hour).padStart(2, '0')}:00{' '}
          {window.timezone} ({window.open ? 'open now' : 'closed now'}) · up to {config.limits.max_concurrent_calls}{' '}
          concurrent calls · vendor hold limit {config.limits.hold_timeout_seconds}s · retention{' '}
          {config.data_retention_days} days
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <StatusPill label={config.provider} tone="neutral" />
        {config.is_mock ? <StatusPill label="Mock" tone="warning" /> : null}
        {config.recording_enabled ? <StatusPill label="Recording on" tone="neutral" /> : null}
        {config.speech_mode === 'media_stream' ? <StatusPill label="Media stream" tone="neutral" /> : null}
      </div>
    </div>
  );
}
