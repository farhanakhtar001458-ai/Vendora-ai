'use client';

import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, Scale } from 'lucide-react';
import { Button, ErrorBanner, Skeleton, StatusPill } from '@/components/ui/primitives';
import { api } from '@/lib/api';
import { formatMoney, formatNumber } from '@/lib/format';
import { COMPARISON_CRITERIA, FIELD_LABELS } from '@/lib/voice';
import type { ComparisonCriterionKey, ComparisonVendor, VoiceComparison } from '@/types/voice';

const DEFAULT_WEIGHTS: Record<ComparisonCriterionKey, number> = {
  unit_price: 0.4,
  known_total: 0.25,
  delivery_days: 0.2,
  warranty_months: 0.15,
};

function formatCriterion(key: ComparisonCriterionKey, value: string | null, currency: string): string {
  if (value === null || value === undefined) return 'Not provided';
  if (key === 'unit_price' || key === 'known_total') {
    const amount = Number(value);
    return Number.isFinite(amount) ? formatMoney(amount, currency, { decimals: 2 }) : value;
  }
  const amount = Number(value);
  return Number.isFinite(amount) ? formatNumber(amount, 0) : value;
}

/**
 * Decision support only. The engine never picks a vendor: `recommended_vendor_id` is
 * always null and a missing value is never scored as zero.
 */
export function ComparisonPanel({ rfqId, currency = 'INR' }: { rfqId: string; currency?: string }) {
  const [weights, setWeights] = useState<Record<ComparisonCriterionKey, number>>(DEFAULT_WEIGHTS);
  const [data, setData] = useState<VoiceComparison | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (active: Record<ComparisonCriterionKey, number>) => {
      setLoading(true);
      setError(null);
      try {
        setData(await api.voice.rfqComparison(rfqId, active));
      } catch (err) {
        setError((err as Error).message);
      } finally {
        setLoading(false);
      }
    },
    [rfqId],
  );

  useEffect(() => {
    void load(DEFAULT_WEIGHTS);
  }, [load]);

  if (loading && !data) {
    return (
      <div className="space-y-3">
        <Skeleton className="h-4 w-48" />
        <Skeleton className="h-24 w-full" />
      </div>
    );
  }
  if (error) return <ErrorBanner message={error} onRetry={() => void load(weights)} />;
  if (!data) return null;

  const totalWeight = Object.values(data.weights).reduce((sum, value) => sum + value, 0) || 1;

  return (
    <div className="space-y-5">
      <div className="flex items-start gap-2 rounded-control border border-border bg-canvas px-4 py-3 text-[13px] text-ink-secondary">
        <Scale size={16} className="mt-0.5 shrink-0 text-ink-muted" aria-hidden />
        <p>{data.note}</p>
      </div>

      {data.includes_simulated ? (
        <div className="flex items-start gap-2 rounded-control border border-warning-border bg-warning-soft px-4 py-3 text-[13px] text-warning">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" aria-hidden />
          <p>This comparison includes simulated calls. Simulated quotations never become RFQ quotes.</p>
        </div>
      ) : null}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {COMPARISON_CRITERIA.map((criterion) => (
          <label key={criterion.key} className="block rounded-control border border-border p-3">
            <span className="flex items-center justify-between text-[12px] font-medium text-ink">
              {criterion.label}
              <span className="vnd-num text-ink-secondary">
                {Math.round(((data.weights[criterion.key] ?? 0) / totalWeight) * 100)}%
              </span>
            </span>
            <input
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={weights[criterion.key]}
              onChange={(event) =>
                setWeights((current) => ({ ...current, [criterion.key]: Number(event.target.value) }))
              }
              className="mt-2 w-full accent-accent"
              aria-label={`${criterion.label} importance`}
            />
            <span className="text-[11px] text-ink-muted">{criterion.hint}</span>
          </label>
        ))}
      </div>
      <div className="flex items-center gap-2">
        <Button variant="secondary" onClick={() => void load(weights)} loading={loading}>
          Recalculate
        </Button>
        <Button variant="ghost" onClick={() => setWeights(DEFAULT_WEIGHTS)}>
          Reset weights
        </Button>
      </div>

      {data.vendors.length === 0 ? (
        <p className="text-[13px] text-ink-secondary">No voice quotations captured for this RFQ yet.</p>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="vnd-table">
              <thead>
                <tr>
                  <th>Rank</th>
                  <th>Vendor</th>
                  {data.criteria.map((criterion) => (
                    <th key={criterion.key} className="num">
                      {criterion.label}
                    </th>
                  ))}
                  <th className="num">Coverage</th>
                  <th className="num">Weighted score</th>
                </tr>
              </thead>
              <tbody>
                {data.overall_ranking.map((row) => {
                  const vendor: ComparisonVendor | undefined = data.vendors.find(
                    (item) => item.vendor_id === row.vendor_id,
                  );
                  return (
                    <tr key={row.vendor_id}>
                      <td className="vnd-num text-[13px]">{row.rank}</td>
                      <td>
                        <span className="text-[13px] font-medium text-ink">{row.vendor_name}</span>
                        {vendor?.is_simulated ? (
                          <StatusPill label="Simulated" tone="warning" className="ml-2" />
                        ) : null}
                      </td>
                      {data.criteria.map((criterion) => {
                        const component = vendor?.components?.[criterion.key];
                        const missing = component?.status === 'not_provided';
                        return (
                          <td key={criterion.key} className="num vnd-num text-[13px]">
                            {missing ? (
                              <span className="text-ink-muted">Not provided</span>
                            ) : (
                              formatCriterion(criterion.key, component?.value ?? null, currency)
                            )}
                          </td>
                        );
                      })}
                      <td className="num vnd-num text-[13px]">{Math.round((row.coverage ?? 0) * 100)}%</td>
                      <td className="num vnd-num text-[13px]">
                        {row.overall_score === null || row.overall_score === undefined
                          ? '—'
                          : Math.round(row.overall_score * 100)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {data.overall_ranking.some((row) => (row.missing ?? []).length > 0) ? (
            <div className="text-[12px] text-ink-secondary">
              <p className="font-medium text-ink">Incomplete data</p>
              <ul className="mt-1 space-y-0.5">
                {data.overall_ranking
                  .filter((row) => (row.missing ?? []).length > 0)
                  .map((row) => (
                    <li key={row.vendor_id}>
                      {row.vendor_name}: {(row.missing ?? []).map((key) => FIELD_LABELS[key] ?? key).join(', ')} — not
                      scored, never treated as zero.
                    </li>
                  ))}
              </ul>
            </div>
          ) : null}

          <div className="grid gap-4 sm:grid-cols-2">
            {data.criteria.map((criterion) => (
              <div key={criterion.key} className="rounded-control border border-border p-3">
                <p className="text-[12px] font-medium text-ink">{criterion.label}</p>
                <ol className="mt-2 space-y-1">
                  {(data.rankings[criterion.key] ?? []).map((row) => (
                    <li key={row.vendor_id} className="flex items-center justify-between text-[13px]">
                      <span className="text-ink-secondary">
                        {row.rank}. {row.vendor_name}
                      </span>
                      <span className="vnd-num">{formatCriterion(criterion.key, row.value, currency)}</span>
                    </li>
                  ))}
                  {(data.rankings[criterion.key] ?? []).length === 0 ? (
                    <li className="text-[12px] text-ink-muted">No vendor provided this.</li>
                  ) : null}
                </ol>
              </div>
            ))}
          </div>
        </>
      )}

      <p className="text-[12px] text-ink-secondary">
        Recommended vendor: <strong className="font-medium text-ink">none — the buyer decides.</strong>
      </p>
    </div>
  );
}
