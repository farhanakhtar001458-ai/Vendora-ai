'use client';

import { useEffect, useMemo, useState } from 'react';
import { Building2, Check, Search } from 'lucide-react';
import { Button, Field, SlideOver } from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api, ApiError, type RfqCreatePayload } from '@/lib/api';
import { CHANNEL_LABELS, UNITS } from '@/lib/constants';
import { formatMoney } from '@/lib/format';
import { cn } from '@/lib/cn';
import type { DispatchChannel, Rfq, Vendor } from '@/types/api';

const CHANNELS: Array<'EMAIL' | 'WHATSAPP' | 'BOTH'> = ['BOTH', 'EMAIL', 'WHATSAPP'];

function defaultDeadline(): string {
  const date = new Date();
  date.setDate(date.getDate() + 10);
  return date.toISOString().slice(0, 10);
}

export function CreateRfqDrawer({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (rfq: Rfq) => void;
}) {
  const { toast } = useToast();
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [loadingVendors, setLoadingVendors] = useState(false);
  const [search, setSearch] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [form, setForm] = useState({
    title: '',
    item_name: '',
    quantity: '100',
    unit: 'NOS',
    specs: '',
    target_budget: '',
    deadline: defaultDeadline(),
    channels: 'BOTH' as 'EMAIL' | 'WHATSAPP' | 'BOTH',
    dispatch_now: true,
  });

  useEffect(() => {
    if (!open) return;
    setError(null);
    setLoadingVendors(true);
    api
      .listVendors({ limit: 100 })
      .then((res) => setVendors(res.items))
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoadingVendors(false));
  }, [open]);

  useEffect(() => {
    if (open) return;
    setSelected([]);
    setSearch('');
  }, [open]);

  const filtered = useMemo(() => {
    const term = search.trim().toLowerCase();
    if (!term) return vendors;
    return vendors.filter((vendor) =>
      [vendor.company_name, vendor.category, vendor.city]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(term)),
    );
  }, [vendors, search]);

  const estimatedValue = useMemo(() => {
    const budget = Number(form.target_budget);
    return Number.isFinite(budget) && budget > 0 ? budget : null;
  }, [form.target_budget]);

  function toggleVendor(id: string) {
    setSelected((current) =>
      current.includes(id) ? current.filter((item) => item !== id) : current.length >= 10 ? current : [...current, id],
    );
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    if (selected.length === 0) {
      setError('Select at least one vendor to receive this RFQ.');
      return;
    }
    setSubmitting(true);
    try {
      const payload: RfqCreatePayload = {
        title: form.title.trim(),
        item_name: form.item_name.trim(),
        quantity: Number(form.quantity),
        unit: form.unit,
        specs: form.specs.trim() || undefined,
        target_budget: form.target_budget ? Number(form.target_budget) : null,
        deadline: form.deadline,
        vendor_ids: selected,
        channels: form.channels,
        dispatch_now: form.dispatch_now,
      };
      const rfq = await api.createRfq(payload);
      toast(form.dispatch_now ? `RFQ ${rfq.rfq_code} dispatched to ${selected.length} vendors` : `RFQ ${rfq.rfq_code} saved as draft`, {
        variant: 'success',
      });
      onCreated(rfq);
      resetForm();
      onClose();
    } catch (err) {
      const apiError = err as ApiError;
      setError(apiError.message);
      toast('Could not create RFQ', { variant: 'error', description: apiError.message });
    } finally {
      setSubmitting(false);
    }
  }

  function resetForm() {
    setForm({
      title: '',
      item_name: '',
      quantity: '100',
      unit: 'NOS',
      specs: '',
      target_budget: '',
      deadline: defaultDeadline(),
      channels: 'BOTH',
      dispatch_now: true,
    });
    setSelected([]);
  }

  return (
    <SlideOver
      open={open}
      onClose={onClose}
      title="New RFQ"
      description="Describe the requirement once — Vendora handles dispatch, parsing and comparison."
      width="max-w-2xl"
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={submitting}>
            Cancel
          </Button>
          <Button form="create-rfq-form" type="submit" loading={submitting}>
            {form.dispatch_now ? `Create & dispatch (${selected.length})` : 'Save draft'}
          </Button>
        </>
      }
    >
      <form id="create-rfq-form" onSubmit={submit} className="space-y-5">
        {error ? (
          <div role="alert" className="rounded-control border border-danger-border bg-danger-soft px-3 py-2 text-[12px] font-medium text-danger">
            {error}
          </div>
        ) : null}

        <div className="space-y-3">
          <p className="vnd-label">Requirement</p>
          <Field label="RFQ title" htmlFor="title" required>
            <input
              id="title"
              required
              minLength={3}
              value={form.title}
              onChange={(event) => setForm({ ...form, title: event.target.value })}
              className="vnd-input"
              placeholder="MS Angle 50x50x6 — Q1 structural steel"
            />
          </Field>

          <div className="grid grid-cols-2 gap-3">
            <Field label="Item" htmlFor="item_name" required>
              <input
                id="item_name"
                required
                value={form.item_name}
                onChange={(event) => setForm({ ...form, item_name: event.target.value })}
                className="vnd-input"
                placeholder="MS Angle 50x50x6"
              />
            </Field>
            <div className="grid grid-cols-2 gap-2">
              <Field label="Quantity" htmlFor="quantity" required>
                <input
                  id="quantity"
                  type="number"
                  min={1}
                  step="any"
                  required
                  value={form.quantity}
                  onChange={(event) => setForm({ ...form, quantity: event.target.value })}
                  className="vnd-input font-mono tabular-nums"
                />
              </Field>
              <Field label="Unit" htmlFor="unit">
                <select
                  id="unit"
                  value={form.unit}
                  onChange={(event) => setForm({ ...form, unit: event.target.value })}
                  className="vnd-select"
                >
                  {UNITS.map((unit) => (
                    <option key={unit} value={unit}>
                      {unit}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
          </div>

          <Field label="Specifications" htmlFor="specs" hint="Grade, tolerance, packing, delivery location">
            <textarea
              id="specs"
              rows={3}
              value={form.specs}
              onChange={(event) => setForm({ ...form, specs: event.target.value })}
              className="vnd-textarea"
              placeholder="IS 2062 E250, 6 m lengths, mill test certificate required, delivery to Bhopal plant."
            />
          </Field>

          <div className="grid grid-cols-2 gap-3">
            <Field
              label="Target budget"
              htmlFor="target_budget"
              hint={estimatedValue ? formatMoney(estimatedValue) : 'Optional — used to flag over-budget quotes'}
            >
              <input
                id="target_budget"
                type="number"
                min={0}
                step={1000}
                value={form.target_budget}
                onChange={(event) => setForm({ ...form, target_budget: event.target.value })}
                className="vnd-input font-mono tabular-nums"
                placeholder="850000"
              />
            </Field>
            <Field label="Response deadline" htmlFor="deadline" required>
              <input
                id="deadline"
                type="date"
                required
                value={form.deadline}
                onChange={(event) => setForm({ ...form, deadline: event.target.value })}
                className="vnd-input font-mono"
              />
            </Field>
          </div>
        </div>

        <div className="space-y-2.5 border-t border-border pt-4">
          <p className="vnd-label">Dispatch channel</p>
          <div className="grid grid-cols-3 gap-2">
            {CHANNELS.map((channel) => (
              <button
                key={channel}
                type="button"
                onClick={() => setForm({ ...form, channels: channel })}
                className={cn(
                  'rounded-control border px-3 py-2 text-left transition-colors',
                  form.channels === channel
                    ? 'border-accent bg-accent-soft'
                    : 'border-border bg-surface hover:bg-canvas',
                )}
              >
                <span className="block text-[12px] font-medium text-ink">
                  {CHANNEL_LABELS[channel as DispatchChannel]}
                </span>
                <span className="text-[11px] text-ink-muted">
                  {channel === 'WHATSAPP' ? 'Mobile-first suppliers' : channel === 'EMAIL' ? 'Formal quotations' : 'Reach everyone'}
                </span>
              </button>
            ))}
          </div>
          <label className="mt-2 flex items-center gap-2 text-[12px] text-ink-secondary">
            <input
              type="checkbox"
              checked={form.dispatch_now}
              onChange={(event) => setForm({ ...form, dispatch_now: event.target.checked })}
              className="h-3.5 w-3.5 rounded border-border accent-ink"
            />
            Dispatch immediately after saving
          </label>
        </div>

        <div className="space-y-2.5 border-t border-border pt-4">
          <div className="flex items-center justify-between gap-2">
            <p className="vnd-label">Vendors ({selected.length}/10)</p>
            <button
              type="button"
              onClick={() => setSelected(selected.length === filtered.length ? [] : filtered.slice(0, 10).map((v) => v.id))}
              className="text-[11px] font-medium text-accent hover:underline"
            >
              {selected.length === filtered.length && filtered.length > 0 ? 'Clear' : 'Select all'}
            </button>
          </div>
          <div className="relative">
            <Search size={14} className="pointer-events-none absolute left-2.5 top-2.5 text-ink-muted" aria-hidden />
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search vendors by name, category or city"
              className="vnd-input pl-8"
              aria-label="Search vendors"
            />
          </div>
          <div className="max-h-60 space-y-1 overflow-y-auto rounded-control border border-border p-1.5">
            {loadingVendors ? (
              Array.from({ length: 3 }).map((_, index) => <div key={index} className="vnd-skeleton h-10" />)
            ) : filtered.length === 0 ? (
              <p className="px-2 py-6 text-center text-[12px] text-ink-muted">
                No vendors match. Add vendors from the Vendors page first.
              </p>
            ) : (
              filtered.map((vendor) => {
                const isSelected = selected.includes(vendor.id);
                return (
                  <button
                    key={vendor.id}
                    type="button"
                    onClick={() => toggleVendor(vendor.id)}
                    aria-pressed={isSelected}
                    className={cn(
                      'flex w-full items-center gap-2.5 rounded-control px-2 py-2 text-left transition-colors',
                      isSelected ? 'bg-accent-soft' : 'hover:bg-canvas',
                    )}
                  >
                    <span
                      className={cn(
                        'flex h-4 w-4 shrink-0 items-center justify-center rounded border',
                        isSelected ? 'border-accent bg-accent text-white' : 'border-border bg-surface',
                      )}
                      aria-hidden
                    >
                      {isSelected ? <Check size={11} strokeWidth={3} /> : null}
                    </span>
                    <Building2 size={13} className="shrink-0 text-ink-muted" aria-hidden />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[12px] font-medium text-ink">{vendor.company_name}</span>
                      <span className="block truncate text-[11px] text-ink-muted">
                        {[vendor.category, vendor.city].filter(Boolean).join(' · ') || 'Uncategorised'}
                      </span>
                    </span>
                    <span className="vnd-num text-[11px] text-ink-secondary">★ {vendor.rating.toFixed(1)}</span>
                  </button>
                );
              })
            )}
          </div>
        </div>
      </form>
    </SlideOver>
  );
}
