'use client';

import { useEffect, useState } from 'react';
import { Button, Field, SlideOver } from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api, ApiError, type VendorPayload } from '@/lib/api';
import { VENDOR_CATEGORIES } from '@/lib/constants';
import type { Vendor } from '@/types/api';

const EMPTY = {
  company_name: '',
  contact_name: '',
  email: '',
  whatsapp_number: '',
  gstin: '',
  category: 'Raw Material',
  city: '',
  rating: '4.0',
  avg_delivery_days: '7',
  phone: '',
  voice_consent: false,
  min_order_quantity: '',
  availability_status: 'AVAILABLE' as 'AVAILABLE' | 'BUSY' | 'UNAVAILABLE',
};

export function VendorDrawer({
  open,
  onClose,
  vendor,
  onSaved,
}: {
  open: boolean;
  onClose: () => void;
  vendor: Vendor | null;
  onSaved: (vendor: Vendor) => void;
}) {
  const { toast } = useToast();
  const [form, setForm] = useState(EMPTY);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    setForm(
      vendor
        ? {
            company_name: vendor.company_name,
            contact_name: vendor.contact_name ?? '',
            email: vendor.email ?? '',
            whatsapp_number: vendor.whatsapp_number ?? '',
            gstin: vendor.gstin ?? '',
            category: vendor.category ?? 'Raw Material',
            city: vendor.city ?? '',
            rating: String(vendor.rating),
            avg_delivery_days: String(vendor.avg_delivery_days),
            // The number is never returned in clear text; blank keeps the one on file.
            phone: '',
            voice_consent: vendor.voice_consent,
            min_order_quantity: vendor.min_order_quantity === null ? '' : String(vendor.min_order_quantity),
            availability_status: vendor.availability_status ?? 'AVAILABLE',
          }
        : EMPTY,
    );
  }, [open, vendor]);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    setSaving(true);
    const payload: VendorPayload = {
      company_name: form.company_name.trim(),
      contact_name: form.contact_name.trim() || null,
      email: form.email.trim() || null,
      whatsapp_number: form.whatsapp_number.trim() || null,
      gstin: form.gstin.trim().toUpperCase() || null,
      category: form.category || null,
      city: form.city.trim() || null,
      rating: Number(form.rating),
      avg_delivery_days: Number(form.avg_delivery_days),
      voice_consent: form.voice_consent,
      min_order_quantity: form.min_order_quantity.trim() ? Number(form.min_order_quantity) : null,
      availability_status: form.availability_status,
    };
    // On edit, an empty phone field means "keep the number on file".
    if (!vendor || form.phone.trim()) payload.phone = form.phone.trim() || null;
    try {
      const saved = vendor ? await api.updateVendor(vendor.id, payload) : await api.createVendor(payload);
      toast(vendor ? 'Vendor updated' : `${saved.company_name} added`, { variant: 'success' });
      onSaved(saved);
      onClose();
    } catch (err) {
      const apiError = err as ApiError;
      setError(apiError.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <SlideOver
      open={open}
      onClose={onClose}
      title={vendor ? 'Edit vendor' : 'Add vendor'}
      description="Vendors receive RFQs over email or WhatsApp and reply with quotations."
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button form="vendor-form" type="submit" loading={saving}>
            {vendor ? 'Save changes' : 'Add vendor'}
          </Button>
        </>
      }
    >
      <form id="vendor-form" onSubmit={submit} className="space-y-4">
        {error ? (
          <div role="alert" className="rounded-control border border-danger-border bg-danger-soft px-3 py-2 text-[12px] font-medium text-danger">
            {error}
          </div>
        ) : null}

        <Field label="Company name" htmlFor="company_name" required>
          <input
            id="company_name"
            required
            value={form.company_name}
            onChange={(event) => setForm({ ...form, company_name: event.target.value })}
            className="vnd-input"
            placeholder="Shreeji Steel Traders"
          />
        </Field>

        <div className="grid grid-cols-2 gap-3">
          <Field label="Contact person" htmlFor="contact_name">
            <input
              id="contact_name"
              value={form.contact_name}
              onChange={(event) => setForm({ ...form, contact_name: event.target.value })}
              className="vnd-input"
              placeholder="Rakesh Shah"
            />
          </Field>
          <Field label="City" htmlFor="city">
            <input
              id="city"
              value={form.city}
              onChange={(event) => setForm({ ...form, city: event.target.value })}
              className="vnd-input"
              placeholder="Indore"
            />
          </Field>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <Field label="Email" htmlFor="email" hint="Quotes requested here">
            <input
              id="email"
              type="email"
              value={form.email}
              onChange={(event) => setForm({ ...form, email: event.target.value })}
              className="vnd-input"
              placeholder="sales@vendor.com"
            />
          </Field>
          <Field label="WhatsApp" htmlFor="whatsapp_number" hint="Include country code">
            <input
              id="whatsapp_number"
              value={form.whatsapp_number}
              onChange={(event) => setForm({ ...form, whatsapp_number: event.target.value })}
              className="vnd-input font-mono"
              placeholder="+91 98260 11223"
            />
          </Field>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <Field label="GSTIN" htmlFor="gstin" hint="Used on purchase orders">
            <input
              id="gstin"
              value={form.gstin}
              onChange={(event) => setForm({ ...form, gstin: event.target.value.toUpperCase() })}
              className="vnd-input font-mono uppercase"
              placeholder="23AABCS1234F1Z9"
            />
          </Field>
          <Field label="Category" htmlFor="category">
            <select
              id="category"
              value={form.category}
              onChange={(event) => setForm({ ...form, category: event.target.value })}
              className="vnd-select"
            >
              {VENDOR_CATEGORIES.map((category) => (
                <option key={category} value={category}>
                  {category}
                </option>
              ))}
            </select>
          </Field>
        </div>

        <div className="rounded-control border border-border bg-canvas p-3">
          <p className="text-[12px] font-semibold text-ink">Voice calling</p>
          <p className="mt-0.5 text-[11px] text-ink-secondary">
            The AI may only call vendors with a number and recorded consent. The number is encrypted and shown masked.
          </p>
          <div className="mt-3 grid grid-cols-2 gap-3">
            <Field
              label="Phone"
              htmlFor="phone"
              hint={vendor?.phone_masked ? `On file: ${vendor.phone_masked}. Leave blank to keep it.` : '10-digit mobile or +country code'}
            >
              <input
                id="phone"
                value={form.phone}
                onChange={(event) => setForm({ ...form, phone: event.target.value })}
                className="vnd-input font-mono"
                placeholder="+91 98260 11223"
                autoComplete="tel"
                maxLength={24}
              />
            </Field>
            <Field label="Availability" htmlFor="availability_status">
              <select
                id="availability_status"
                value={form.availability_status}
                onChange={(event) =>
                  setForm({ ...form, availability_status: event.target.value as typeof form.availability_status })
                }
                className="vnd-select"
              >
                <option value="AVAILABLE">Available</option>
                <option value="BUSY">Busy</option>
                <option value="UNAVAILABLE">Unavailable</option>
              </select>
            </Field>
            <Field label="Minimum order quantity" htmlFor="min_order_quantity" hint="Optional; larger than the RFQ excludes the vendor">
              <input
                id="min_order_quantity"
                type="number"
                min={0}
                step="any"
                value={form.min_order_quantity}
                onChange={(event) => setForm({ ...form, min_order_quantity: event.target.value })}
                className="vnd-input font-mono tabular-nums"
              />
            </Field>
            <div className="flex items-end pb-1">
              <label className="flex items-start gap-2 text-[12px] text-ink">
                <input
                  type="checkbox"
                  className="mt-0.5 h-4 w-4 rounded border-border accent-accent"
                  checked={form.voice_consent}
                  onChange={(event) => setForm({ ...form, voice_consent: event.target.checked })}
                />
                <span>
                  This vendor has agreed to receive AI voice calls
                  {vendor?.voice_consent_at ? (
                    <span className="block text-[11px] text-ink-muted">Recorded {vendor.voice_consent_at.slice(0, 10)}</span>
                  ) : null}
                </span>
              </label>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <Field label="Rating" htmlFor="rating" hint="0 – 5, drives 15% of the score">
            <input
              id="rating"
              type="number"
              min={0}
              max={5}
              step={0.1}
              value={form.rating}
              onChange={(event) => setForm({ ...form, rating: event.target.value })}
              className="vnd-input font-mono tabular-nums"
            />
          </Field>
          <Field label="Avg delivery" htmlFor="avg_delivery_days" hint="Days, typical">
            <input
              id="avg_delivery_days"
              type="number"
              min={0}
              max={365}
              value={form.avg_delivery_days}
              onChange={(event) => setForm({ ...form, avg_delivery_days: event.target.value })}
              className="vnd-input font-mono tabular-nums"
            />
          </Field>
        </div>
      </form>
    </SlideOver>
  );
}
