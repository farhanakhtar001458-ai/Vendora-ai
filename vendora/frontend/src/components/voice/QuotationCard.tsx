'use client';

import { useState } from 'react';
import { AlertCircle, CheckCircle2, FileCheck2, ShieldCheck } from 'lucide-react';
import { Button, Field, Modal, StatusPill } from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api } from '@/lib/api';
import { cn } from '@/lib/cn';
import { formatMoney, formatNumber } from '@/lib/format';
import { FIELD_LABELS, QUOTATION_FIELDS, QUOTATION_STATUS_LABELS, QUOTATION_STATUS_TONES } from '@/lib/voice';
import type { QuotationClaim, VoiceQuotation } from '@/types/voice';

function renderValue(key: string, value: unknown, kind: string, currency: string): string {
  if (value === null || value === undefined || value === '') return 'Not provided';
  if (kind === 'money') {
    const amount = Number(value);
    return Number.isFinite(amount) ? formatMoney(amount, currency, { decimals: 2 }) : String(value);
  }
  if (kind === 'number') {
    const amount = Number(value);
    return Number.isFinite(amount) ? formatNumber(amount, key === 'gst_percent' ? 2 : 0) : String(value);
  }
  if (kind === 'boolean') return value === true ? 'Yes' : value === false ? 'No' : String(value);
  return String(value);
}

/**
 * Structured quotation captured on a call.
 *
 * Three states are kept visually distinct and are never merged:
 *  - "Not provided" — the vendor never stated it (never shown as 0).
 *  - "Vendor claim" — stated on the call, with the spoken evidence, not verified.
 *  - "Verified" — confirmed against evidence the buyer entered.
 */
export function QuotationCard({
  quotation,
  currency = 'INR',
  canVerify = false,
  onUpdated,
}: {
  quotation: VoiceQuotation;
  currency?: string;
  canVerify?: boolean;
  onUpdated?: (quotation: VoiceQuotation) => void;
}) {
  const { toast } = useToast();
  const [verifying, setVerifying] = useState<string | null>(null);
  const [evidence, setEvidence] = useState('');
  const [saving, setSaving] = useState(false);

  const claimsByField = new Map<string, QuotationClaim>();
  for (const claim of quotation.claims ?? []) {
    if (!claimsByField.has(claim.field)) claimsByField.set(claim.field, claim);
  }
  const notProvided = new Set(quotation.not_provided ?? []);
  const verified = quotation.verified ?? {};

  async function verify() {
    if (!verifying || !evidence.trim()) return;
    setSaving(true);
    try {
      const updated = await api.voice.verifyQuotation(quotation.id, { [verifying]: evidence.trim() });
      toast('Field marked as verified', { variant: 'success', description: FIELD_LABELS[verifying] ?? verifying });
      setVerifying(null);
      setEvidence('');
      onUpdated?.(updated);
    } catch (err) {
      toast('Could not verify the field', { variant: 'error', description: (err as Error).message });
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill
          label={QUOTATION_STATUS_LABELS[quotation.status] ?? quotation.status}
          tone={QUOTATION_STATUS_TONES[quotation.status] ?? 'neutral'}
        />
        <StatusPill label={`Source: ${quotation.source}`} tone={quotation.source === 'SIMULATED' ? 'warning' : 'neutral'} />
        {quotation.extraction_confidence ? (
          <span className="vnd-num text-[11px] text-ink-muted">
            extraction confidence {Math.round(Number(quotation.extraction_confidence) * 100)}%
          </span>
        ) : null}
      </div>

      <div className="overflow-x-auto">
        <table className="vnd-table">
          <thead>
            <tr>
              <th>Field</th>
              <th className="num">Value</th>
              <th>Provenance</th>
              {canVerify ? <th aria-label="Actions" /> : null}
            </tr>
          </thead>
          <tbody>
            {QUOTATION_FIELDS.map((field) => {
              const raw = (quotation as unknown as Record<string, unknown>)[field.key];
              const missing = notProvided.has(field.key) || raw === null || raw === undefined;
              const claim = claimsByField.get(field.key);
              const evidenceText = verified[field.key];
              return (
                <tr key={field.key} className={cn(missing && 'bg-canvas/60')}>
                  <td className="text-[13px] text-ink-secondary">{field.label}</td>
                  <td className="num vnd-num text-[13px]">
                    {missing ? (
                      <span className="text-ink-muted">Not provided</span>
                    ) : (
                      renderValue(field.key, raw, field.kind, currency)
                    )}
                  </td>
                  <td className="text-[12px]">
                    {evidenceText ? (
                      <span className="inline-flex items-start gap-1.5 text-success">
                        <ShieldCheck size={14} className="mt-0.5 shrink-0" aria-hidden />
                        <span>
                          <strong className="font-medium">Verified</strong> — {evidenceText}
                        </span>
                      </span>
                    ) : missing ? (
                      <span className="inline-flex items-center gap-1.5 text-ink-muted">
                        <AlertCircle size={14} aria-hidden />
                        Never stated on the call
                      </span>
                    ) : (
                      <span className="inline-flex items-start gap-1.5 text-warning">
                        <FileCheck2 size={14} className="mt-0.5 shrink-0" aria-hidden />
                        <span>
                          Vendor claim, not verified
                          {claim?.evidence ? <span className="text-ink-secondary"> — “{claim.evidence}”</span> : null}
                        </span>
                      </span>
                    )}
                  </td>
                  {canVerify ? (
                    <td className="text-right">
                      {!missing && !evidenceText ? (
                        <Button variant="ghost" className="h-7 px-2 text-[12px]" onClick={() => setVerifying(field.key)}>
                          Verify
                        </Button>
                      ) : null}
                    </td>
                  ) : null}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="flex flex-wrap items-start gap-3 rounded-control border border-border bg-canvas px-4 py-3">
        {quotation.known_total ? (
          <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-success" aria-hidden />
        ) : (
          <AlertCircle size={16} className="mt-0.5 shrink-0 text-warning" aria-hidden />
        )}
        <div className="text-[13px]">
          {quotation.known_total ? (
            <>
              <p className="font-medium text-ink">
                Known total: <span className="vnd-num">{formatMoney(Number(quotation.known_total), currency, { decimals: 2 })}</span>
              </p>
              <p className="text-[12px] text-ink-secondary">
                Sum of the components the vendor actually stated. It excludes anything listed as “Not provided”.
              </p>
            </>
          ) : (
            <>
              <p className="font-medium text-ink">A total cannot be calculated</p>
              <p className="text-[12px] text-ink-secondary">
                A cost component was never stated. Missing values are never treated as zero.
              </p>
            </>
          )}
        </div>
      </div>

      {quotation.quote_id ? (
        <p className="text-[12px] text-ink-secondary">
          This quotation was complete enough to be mirrored into the RFQ quote table.
        </p>
      ) : (
        <p className="text-[12px] text-ink-secondary">
          Not mirrored into the RFQ quote table: a voice quotation is only mirrored when every commercial term is present and
          the call was not simulated.
        </p>
      )}

      <Modal
        open={verifying !== null}
        onClose={() => setVerifying(null)}
        title={`Verify ${verifying ? (FIELD_LABELS[verifying] ?? verifying) : ''}`}
        description="Record the evidence you checked. The field moves from “vendor claim” to “verified”."
        footer={
          <>
            <Button variant="secondary" onClick={() => setVerifying(null)}>
              Cancel
            </Button>
            <Button onClick={() => void verify()} loading={saving} disabled={!evidence.trim()}>
              Mark verified
            </Button>
          </>
        }
      >
        <Field
          label="Evidence"
          required
          hint="e.g. GSTIN on file matches, written quote PDF, email confirmation from the vendor."
          htmlFor="verify-evidence"
        >
          <textarea
            id="verify-evidence"
            className="vnd-textarea"
            rows={3}
            value={evidence}
            onChange={(event) => setEvidence(event.target.value)}
            maxLength={500}
          />
        </Field>
      </Modal>
    </div>
  );
}
