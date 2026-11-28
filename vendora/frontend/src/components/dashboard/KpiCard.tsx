import type { LucideIcon } from 'lucide-react';
import { cn } from '@/lib/cn';

const TONES = {
  neutral: 'text-ink',
  accent: 'text-accent',
  success: 'text-success',
  warning: 'text-warning',
  danger: 'text-danger',
} as const;

export function KpiCard({
  label,
  value,
  hint,
  icon: Icon,
  tone = 'neutral',
  trend,
}: {
  label: string;
  value: string;
  hint?: string;
  icon: LucideIcon;
  tone?: keyof typeof TONES;
  trend?: { value: string; positive: boolean };
}) {
  return (
    <div className="vnd-card-padded">
      <div className="flex items-start justify-between gap-3">
        <p className="vnd-label">{label}</p>
        <Icon size={15} className="text-ink-muted" aria-hidden />
      </div>
      <p className={cn('vnd-num mt-2.5 text-[24px] font-semibold leading-8 tracking-tight', TONES[tone])}>
        {value}
      </p>
      <div className="mt-1 flex items-center gap-2">
        {trend ? (
          <span
            className={cn(
              'vnd-num text-[11px] font-medium',
              trend.positive ? 'text-success' : 'text-danger',
            )}
          >
            {trend.value}
          </span>
        ) : null}
        {hint ? <p className="text-[11px] text-ink-muted">{hint}</p> : null}
      </div>
    </div>
  );
}
