'use client';

import { formatMoney } from '@/lib/format';

/**
 * Dependency-free bar chart for monthly realised savings.
 * Bars are pure CSS so the page stays light and server-rendered friendly.
 */
export function SavingsChart({
  data,
  currency,
}: {
  data: Array<{ label: string; saved: number }>;
  currency: string;
}) {
  const max = Math.max(1, ...data.map((point) => point.saved));
  const total = data.reduce((sum, point) => sum + point.saved, 0);

  return (
    <div>
      <div className="flex items-end gap-2 sm:gap-3" style={{ height: 132 }} role="img" aria-label="Monthly savings">
        {data.map((point) => {
          const height = point.saved > 0 ? Math.max(6, Math.round((point.saved / max) * 112)) : 3;
          return (
            <div key={point.label} className="group flex h-full flex-1 flex-col items-center justify-end gap-1.5">
              <span className="vnd-num pointer-events-none text-[10px] text-ink-muted opacity-0 transition-opacity group-hover:opacity-100">
                {formatMoney(point.saved, currency, { compact: true })}
              </span>
              <div
                className="w-full rounded-t-[3px] bg-ink/85 transition-colors group-hover:bg-accent"
                style={{ height }}
                title={`${point.label}: ${formatMoney(point.saved, currency, { decimals: 2 })}`}
              />
              <span className="text-[10px] text-ink-muted">{point.label}</span>
            </div>
          );
        })}
      </div>
      <p className="mt-4 border-t border-border pt-3 text-[12px] text-ink-secondary">
        Realised savings over 6 months{' '}
        <span className="vnd-num ml-1 font-medium text-ink">
          {formatMoney(total, currency, { compact: true })}
        </span>
      </p>
    </div>
  );
}
