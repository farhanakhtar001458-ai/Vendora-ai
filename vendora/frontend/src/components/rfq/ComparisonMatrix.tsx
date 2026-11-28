'use client';

import { AlertTriangle, Crown, Sparkles, Trophy } from 'lucide-react';
import { formatMoney, formatPercent } from '@/lib/format';
import { cn } from '@/lib/cn';
import type { Comparison, ComparisonRow } from '@/types/api';

const WEIGHT_LABELS: Array<{ key: keyof Comparison['weights']; label: string }> = [
  { key: 'landed_cost', label: 'Cost' },
  { key: 'delivery', label: 'Delivery' },
  { key: 'rating', label: 'Rating' },
  { key: 'credit', label: 'Credit' },
];

function ScoreBar({ value }: { value: number }) {
  return (
    <div className="flex items-center justify-end gap-2">
      <div className="h-1.5 w-14 overflow-hidden rounded-full bg-canvas" aria-hidden>
        <div
          className={cn('h-full rounded-full', value >= 85 ? 'bg-success' : value >= 65 ? 'bg-accent' : 'bg-warning')}
          style={{ width: `${Math.max(2, Math.min(100, value))}%` }}
        />
      </div>
      <span className="vnd-num text-[12px] font-medium text-ink">{value.toFixed(1)}</span>
    </div>
  );
}

export function ComparisonMatrix({
  comparison,
  onSelect,
  selectedQuoteId,
  locked,
}: {
  comparison: Comparison;
  onSelect: (row: ComparisonRow) => void;
  selectedQuoteId?: string | null;
  locked?: boolean;
}) {
  const currency = comparison.rfq.target_currency;
  const { rows } = comparison;

  if (rows.length === 0) {
    return (
      <div className="px-5 py-12 text-center">
        <Sparkles size={20} className="mx-auto text-ink-muted" aria-hidden />
        <p className="mt-2 text-[13px] font-medium text-ink">No quotes to compare yet</p>
        <p className="mt-1 text-[12px] text-ink-secondary">
          Upload a vendor quote or run the dev simulator to see the matrix populate.
        </p>
      </div>
    );
  }

  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 border-b border-border bg-canvas px-4 py-2">
        <span className="vnd-label">Scoring weights</span>
        {WEIGHT_LABELS.map(({ key, label }) => (
          <span key={key} className="vnd-num text-[11px] text-ink-secondary">
            {label} {Math.round(comparison.weights[key] * 100)}%
          </span>
        ))}
        <span className="ml-auto flex items-center gap-3">
          <span className="vnd-num text-[11px] text-ink-secondary">
            Spread {formatMoney(comparison.potential_savings, currency)}
          </span>
          <span className="vnd-pill-success">{formatPercent(comparison.savings_percent)} saving</span>
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="vnd-table">
          <thead>
            <tr>
              <th className="w-10">#</th>
              <th>Vendor</th>
              <th className="num">Unit price</th>
              <th className="num">Freight</th>
              <th className="num">GST</th>
              <th className="num">Landed cost</th>
              <th className="num">Credit</th>
              <th className="num">Delivery</th>
              <th className="num">AI score</th>
              <th className="w-14" aria-label="Select" />
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const isSelected = selectedQuoteId === row.quote_id;
              const overBudget =
                comparison.target_budget !== null && row.total_landed_cost > comparison.target_budget;
              return (
                <tr
                  key={row.quote_id}
                  className={cn('cursor-pointer', isSelected && 'bg-accent-soft/60 hover:bg-accent-soft/60')}
                  onClick={() => onSelect(row)}
                >
                  <td className="vnd-num text-[12px] text-ink-muted">{row.rank}</td>
                  <td>
                    <div className="flex items-center gap-1.5">
                      <span className="text-[13px] font-medium text-ink">{row.vendor_name}</span>
                      {row.is_best_score ? (
                        <span className="vnd-pill-success" title="Best weighted score">
                          <Trophy size={10} aria-hidden /> Best
                        </span>
                      ) : null}
                      {row.is_lowest_landed_cost ? (
                        <span className="vnd-pill-accent" title="Lowest landed cost">
                          <Crown size={10} aria-hidden /> Lowest
                        </span>
                      ) : null}
                    </div>
                    <div className="mt-0.5 flex items-center gap-2">
                      <span className="vnd-num text-[11px] text-ink-muted">★ {row.vendor_rating.toFixed(1)}</span>
                      {row.anomalies.length > 0 ? (
                        <span
                          className={cn(
                            'inline-flex items-center gap-1 text-[10px] font-medium',
                            row.anomalies.some((a) => a.severity === 'danger') ? 'text-danger' : 'text-warning',
                          )}
                          title={row.anomalies.map((a) => a.message).join('\n')}
                        >
                          <AlertTriangle size={10} aria-hidden />
                          {row.anomalies.length} flag{row.anomalies.length > 1 ? 's' : ''}
                        </span>
                      ) : null}
                      {overBudget ? (
                        <span className="text-[10px] font-medium text-warning">over target</span>
                      ) : null}
                    </div>
                  </td>
                  <td className="num">{formatMoney(row.unit_price, currency, { decimals: 2 })}</td>
                  <td className="num">{formatMoney(row.freight_cost, currency, { decimals: 2 })}</td>
                  <td className="num">{row.gst_percent}%</td>
                  <td className="num font-medium text-ink">
                    {formatMoney(row.total_landed_cost, currency, { decimals: 2 })}
                    {row.savings_vs_highest > 0 ? (
                      <span className="block text-[10px] font-normal text-success">
                        −{formatMoney(row.savings_vs_highest, currency, { decimals: 0 })}
                      </span>
                    ) : null}
                  </td>
                  <td className="num">{row.credit_days}d</td>
                  <td className="num">{row.delivery_days}d</td>
                  <td className="num">
                    <ScoreBar value={row.ai_score} />
                    <div className="mt-0.5 flex items-center justify-end gap-1.5 text-[10px] text-ink-muted">
                      <span className="vnd-num">conf {formatPercent(row.confidence_score * 100, 0)}</span>
                    </div>
                  </td>
                  <td>
                    <input
                      type="radio"
                      name="winning-quote"
                      checked={isSelected}
                      onChange={() => onSelect(row)}
                      onClick={(event) => event.stopPropagation()}
                      disabled={locked}
                      className="h-3.5 w-3.5 accent-ink"
                      aria-label={`Select ${row.vendor_name}`}
                    />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-2.5">
        <p className="text-[11px] text-ink-muted">
          Landed cost = (unit price × qty + freight) × (1 + GST). Ranking blends cost, delivery, rating and credit.
        </p>
        {comparison.target_budget !== null ? (
          <p className="vnd-num text-[11px] text-ink-secondary">
            Target {formatMoney(comparison.target_budget, currency)}
          </p>
        ) : null}
      </div>
    </div>
  );
}
