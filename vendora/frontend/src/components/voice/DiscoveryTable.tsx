'use client';

import { Check, PhoneOff } from 'lucide-react';
import { StatusPill } from '@/components/ui/primitives';
import { cn } from '@/lib/cn';
import { formatNumber } from '@/lib/format';
import type { DiscoveredVendor } from '@/types/voice';

/**
 * Vendor discovery for an RFQ: who can be called, why, and who cannot.
 * Excluded vendors are shown with the reason — they are never silently dropped.
 */
export function DiscoveryTable({
  vendors,
  selected,
  onToggle,
  disabled = false,
}: {
  vendors: DiscoveredVendor[];
  selected: string[];
  onToggle?: (vendorId: string) => void;
  disabled?: boolean;
}) {
  if (vendors.length === 0) {
    return <p className="text-[13px] text-ink-secondary">No vendors found for this RFQ.</p>;
  }
  const selectable = Boolean(onToggle);
  return (
    <div className="overflow-x-auto">
      <table className="vnd-table">
        <thead>
          <tr>
            {selectable ? <th aria-label="Select" /> : null}
            <th>Vendor</th>
            <th className="num">Score</th>
            <th>Phone</th>
            <th>Why</th>
            <th>Callable</th>
          </tr>
        </thead>
        <tbody>
          {vendors.map((vendor) => {
            const checked = selected.includes(vendor.vendor_id);
            return (
              <tr key={vendor.vendor_id} className={cn(!vendor.eligible && 'bg-canvas/60')}>
                {selectable ? (
                  <td className="w-8">
                    <input
                      type="checkbox"
                      className="h-4 w-4 rounded border-border accent-accent"
                      checked={checked}
                      disabled={disabled || !vendor.eligible}
                      onChange={() => onToggle?.(vendor.vendor_id)}
                      aria-label={`Select ${vendor.company_name}`}
                    />
                  </td>
                ) : null}
                <td>
                  <p className="text-[13px] font-medium text-ink">{vendor.company_name}</p>
                  <p className="text-[11px] text-ink-muted">
                    {[vendor.category, vendor.city, vendor.contact_name].filter(Boolean).join(' · ') || '—'}
                  </p>
                </td>
                <td className="num vnd-num text-[13px]">{formatNumber(vendor.score, 1)}</td>
                <td className="vnd-num text-[12px] text-ink-secondary">{vendor.phone_masked ?? '—'}</td>
                <td className="max-w-[320px] text-[12px] text-ink-secondary">
                  {vendor.eligible ? (
                    <ul className="space-y-0.5">
                      {vendor.reasons.map((reason) => (
                        <li key={reason} className="flex items-start gap-1.5">
                          <Check size={12} className="mt-0.5 shrink-0 text-success" aria-hidden />
                          <span>{reason}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <span className="inline-flex items-start gap-1.5 text-danger">
                      <PhoneOff size={12} className="mt-0.5 shrink-0" aria-hidden />
                      <span>{vendor.exclusion_reason ?? 'Not callable'}</span>
                    </span>
                  )}
                </td>
                <td>
                  {vendor.eligible ? (
                    <StatusPill label="Callable" tone="success" />
                  ) : (
                    <StatusPill label="Excluded" tone="neutral" />
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
