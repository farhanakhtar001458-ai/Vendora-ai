'use client';

import { useState } from 'react';
import { Button, Field } from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api, type VoiceNegotiationCreate } from '@/lib/api';
import { NEGOTIATION_EVENT_LABELS, NEGOTIATION_FIELDS } from '@/lib/voice';
import type { VoiceQuotation } from '@/types/voice';

/** Record a price or term agreed on the three-way conference. */
export function ManualNegotiationForm({
  callId,
  onRecorded,
}: {
  callId: string;
  onRecorded: (quotation: VoiceQuotation) => void | Promise<void>;
}) {
  const { toast } = useToast();
  const [form, setForm] = useState<VoiceNegotiationCreate>({
    event_type: 'PRICE_AGREED',
    field_name: 'unit_price',
    previous_value: '',
    new_value: '',
    proposed_by: 'BUYER',
    accepted: true,
    notes: '',
  });
  const [saving, setSaving] = useState(false);

  async function submit() {
    setSaving(true);
    try {
      const result = await api.voice.recordNegotiation(callId, {
        ...form,
        previous_value: form.previous_value?.trim() || null,
        new_value: form.new_value?.trim() || null,
        notes: form.notes?.trim() || null,
      });
      toast('Negotiation recorded', { variant: 'success', description: 'The quotation now shows the agreed value.' });
      await onRecorded(result.quotation);
    } catch (err) {
      toast('Could not record the change', { variant: 'error', description: (err as Error).message });
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label="Event" htmlFor="neg-event">
        <select
          id="neg-event"
          className="vnd-select"
          value={form.event_type}
          onChange={(event) =>
            setForm((current) => ({
              ...current,
              event_type: event.target.value as VoiceNegotiationCreate['event_type'],
            }))
          }
        >
          {Object.entries(NEGOTIATION_EVENT_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Field" htmlFor="neg-field">
        <select
          id="neg-field"
          className="vnd-select"
          value={form.field_name}
          onChange={(event) => setForm((current) => ({ ...current, field_name: event.target.value }))}
        >
          {NEGOTIATION_FIELDS.map((field) => (
            <option key={field.key} value={field.key}>
              {field.label}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Previous value" htmlFor="neg-prev">
        <input
          id="neg-prev"
          className="vnd-input"
          value={form.previous_value ?? ''}
          onChange={(event) => setForm((current) => ({ ...current, previous_value: event.target.value }))}
          maxLength={255}
        />
      </Field>
      <Field label="New value" htmlFor="neg-new" required>
        <input
          id="neg-new"
          className="vnd-input"
          value={form.new_value ?? ''}
          onChange={(event) => setForm((current) => ({ ...current, new_value: event.target.value }))}
          maxLength={255}
        />
      </Field>
      <Field label="Proposed by" htmlFor="neg-by">
        <select
          id="neg-by"
          className="vnd-select"
          value={form.proposed_by}
          onChange={(event) =>
            setForm((current) => ({ ...current, proposed_by: event.target.value as VoiceNegotiationCreate['proposed_by'] }))
          }
        >
          <option value="BUYER">Buyer</option>
          <option value="VENDOR">Vendor</option>
          <option value="AI_AGENT">AI agent</option>
        </select>
      </Field>
      <Field label="Accepted" htmlFor="neg-accepted">
        <select
          id="neg-accepted"
          className="vnd-select"
          value={form.accepted === null ? 'unknown' : form.accepted ? 'yes' : 'no'}
          onChange={(event) =>
            setForm((current) => ({
              ...current,
              accepted: event.target.value === 'unknown' ? null : event.target.value === 'yes',
            }))
          }
        >
          <option value="yes">Yes</option>
          <option value="no">No</option>
          <option value="unknown">Not yet</option>
        </select>
      </Field>
      <Field label="Notes" htmlFor="neg-notes" className="sm:col-span-2">
        <input
          id="neg-notes"
          className="vnd-input"
          value={form.notes ?? ''}
          onChange={(event) => setForm((current) => ({ ...current, notes: event.target.value }))}
          maxLength={1000}
          placeholder="What was agreed, and by whom"
        />
      </Field>
      <div className="sm:col-span-2">
        <Button onClick={() => void submit()} loading={saving} disabled={!form.new_value?.trim()}>
          Record change
        </Button>
      </div>
    </div>
  );
}
