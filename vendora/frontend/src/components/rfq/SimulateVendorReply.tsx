'use client';

import { useState } from 'react';
import { FlaskConical, Reply } from 'lucide-react';
import { Button } from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api, ApiError } from '@/lib/api';
import { cn } from '@/lib/cn';
import type { Quote, RfqVendor } from '@/types/api';

/**
 * Development-only helper: injects a realistic vendor reply through the real
 * ingestion pipeline. Hidden in production builds (`NEXT_PUBLIC_DEMO_MODE`).
 */
export function SimulateVendorReply({
  rfqId,
  vendors,
  onQuote,
  disabled,
}: {
  rfqId: string;
  vendors: RfqVendor[];
  onQuote: (quote: Quote) => void;
  disabled?: boolean;
}) {
  const { toast } = useToast();
  const [open, setOpen] = useState(false);
  const [vendorId, setVendorId] = useState('');
  const [tone, setTone] = useState<'easy' | 'messy'>('easy');
  const [channel, setChannel] = useState<'EMAIL' | 'WHATSAPP'>('EMAIL');
  const [attachPdf, setAttachPdf] = useState(true);
  const [loading, setLoading] = useState(false);

  function targetVendor(): RfqVendor | undefined {
    return vendors.find((vendor) => vendor.vendor_id === vendorId) ?? vendors[0];
  }

  async function run() {
    const vendor = targetVendor();
    if (!vendor) {
      toast('Dispatch this RFQ to a vendor first', { variant: 'error' });
      return;
    }
    setLoading(true);
    try {
      const result = await api.simulateVendorReply({
        rfq_id: rfqId,
        vendor_id: vendor.vendor_id,
        channel,
        tone,
        attach_pdf: attachPdf && channel === 'EMAIL',
      });
      onQuote(result.quote);
      toast(`Reply from ${vendor.vendor_name} ingested`, {
        variant: 'success',
        description: `Confidence ${(result.quote.confidence_score * 100).toFixed(0)}% · ${result.quote.anomalies.length} flag(s) · score ${result.quote.ai_score.toFixed(1)}`,
      });
    } catch (err) {
      const apiError = err as ApiError;
      toast(apiError.status === 404 ? 'Simulator disabled' : 'Simulation failed', {
        variant: 'error',
        description: apiError.message,
      });
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        disabled={disabled}
        aria-expanded={open}
        className={cn(
          'inline-flex h-8 items-center gap-1.5 rounded-control border border-dashed px-2.5 text-[12px] font-medium transition-colors',
          disabled
            ? 'cursor-not-allowed border-border text-ink-muted'
            : 'border-accent/40 text-accent hover:bg-accent-soft',
        )}
        title="Development only: generate a believable vendor reply"
      >
        <FlaskConical size={13} aria-hidden />
        Simulate reply
      </button>

      {open && !disabled ? (
        <div className="absolute right-0 z-30 mt-2 w-[320px] rounded-card border border-border bg-surface p-3 shadow-popover animate-fade-in">
          <p className="vnd-label mb-2 flex items-center gap-1.5">
            <Reply size={11} aria-hidden /> Simulated vendor reply
          </p>
          <div className="space-y-2">
            <select
              value={vendorId || vendors[0]?.vendor_id || ''}
              onChange={(event) => setVendorId(event.target.value)}
              className="vnd-select h-8 text-[12px]"
              aria-label="Vendor"
            >
              {vendors.map((vendor) => (
                <option key={vendor.vendor_id} value={vendor.vendor_id}>
                  {vendor.vendor_name}
                </option>
              ))}
            </select>
            <div className="grid grid-cols-2 gap-2">
              <select
                value={channel}
                onChange={(event) => setChannel(event.target.value as 'EMAIL' | 'WHATSAPP')}
                className="vnd-select h-8 text-[12px]"
                aria-label="Channel"
              >
                <option value="EMAIL">Email</option>
                <option value="WHATSAPP">WhatsApp</option>
              </select>
              <select
                value={tone}
                onChange={(event) => setTone(event.target.value as 'easy' | 'messy')}
                className="vnd-select h-8 text-[12px]"
                aria-label="Reply style"
              >
                <option value="easy">Clean reply</option>
                <option value="messy">Messy reply</option>
              </select>
            </div>
            <label className="flex items-center gap-2 text-[11px] text-ink-secondary">
              <input
                type="checkbox"
                checked={attachPdf}
                disabled={channel === 'WHATSAPP'}
                onChange={(event) => setAttachPdf(event.target.checked)}
                className="h-3 w-3 rounded border-border accent-ink"
              />
              Attach a quotation PDF {channel === 'WHATSAPP' ? '(email only)' : ''}
            </label>
            <Button onClick={() => void run()} loading={loading} className="h-8 w-full text-[12px]">
              Generate & ingest
            </Button>
            <p className="text-[10px] leading-4 text-ink-muted">
              Dev-only endpoint. Returns 404 when the API runs with ENV=production.
            </p>
          </div>
        </div>
      ) : null}
    </div>
  );
}
