'use client';

import { Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { ArrowLeft, PhoneCall } from 'lucide-react';
import { DiscoveryTable } from '@/components/voice/DiscoveryTable';
import { PhoneVerification } from '@/components/voice/PhoneVerification';
import { ProviderBanner } from '@/components/voice/ProviderBanner';
import { Button, ErrorBanner, Field, PageHeader, SectionCard, Skeleton } from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api } from '@/lib/api';
import { formatDate, formatMoney } from '@/lib/format';
import { newIdempotencyKey, VOICE_LANGUAGES } from '@/lib/voice';
import { useSession } from '@/lib/useSession';
import type { Rfq } from '@/types/api';
import type { DiscoveredVendor, VoiceConfig } from '@/types/voice';

const CLOSED_RFQ_STATUSES = new Set(['PO_ISSUED', 'CANCELLED', 'CLOSED']);

function NewCampaignForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { toast } = useToast();
  const { user, org, refresh: refreshSession } = useSession();

  const [config, setConfig] = useState<VoiceConfig | null>(null);
  const [rfqs, setRfqs] = useState<Rfq[]>([]);
  const [rfqId, setRfqId] = useState(searchParams.get('rfq_id') ?? '');
  const [vendors, setVendors] = useState<DiscoveredVendor[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [loadingVendors, setLoadingVendors] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [idempotencyKey] = useState(newIdempotencyKey);
  const [form, setForm] = useState({
    target_unit_price: '',
    language: 'en-IN' as 'en-IN' | 'hi-IN' | 'hinglish',
    max_vendors: 3,
    delivery_location: '',
    payment_preference: '',
    notes: '',
  });

  const canAct = Boolean(user && ['ADMIN', 'BUYER'].includes(user.role));

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    Promise.all([api.voice.config(), api.listRfqs({ limit: 100 })])
      .then(([configRes, rfqRes]) => {
        if (cancelled) return;
        setConfig(configRes);
        const open = rfqRes.items.filter((rfq) => !CLOSED_RFQ_STATUSES.has(rfq.status));
        setRfqs(open);
        setRfqId((current) => current || open[0]?.id || '');
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const loadVendors = useCallback(async (id: string) => {
    if (!id) {
      setVendors([]);
      return;
    }
    setLoadingVendors(true);
    setError(null);
    try {
      const result = await api.voice.discoverVendors(id);
      setVendors(result.items);
      setSelected(result.items.filter((vendor) => vendor.eligible).slice(0, 3).map((vendor) => vendor.vendor_id));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoadingVendors(false);
    }
  }, []);

  useEffect(() => {
    void loadVendors(rfqId);
  }, [rfqId, loadVendors]);

  const rfq = useMemo(() => rfqs.find((item) => item.id === rfqId) ?? null, [rfqs, rfqId]);
  const eligibleCount = vendors.filter((vendor) => vendor.eligible).length;
  const currency = rfq?.target_currency ?? org?.currency ?? 'INR';

  function toggle(vendorId: string) {
    setSelected((current) =>
      current.includes(vendorId)
        ? current.filter((id) => id !== vendorId)
        : current.length < form.max_vendors
          ? [...current, vendorId]
          : current,
    );
  }

  async function submit() {
    if (!rfq || selected.length === 0) return;
    setSubmitting(true);
    setError(null);
    try {
      const requirements: Record<string, unknown> = {};
      if (form.delivery_location.trim()) requirements.delivery_location = form.delivery_location.trim();
      if (form.payment_preference.trim()) requirements.payment_preference = form.payment_preference.trim();
      if (form.notes.trim()) requirements.notes = form.notes.trim();
      const target = Number(form.target_unit_price);
      const campaign = await api.voice.createCampaign(
        {
          rfq_id: rfq.id,
          vendor_ids: selected,
          language: form.language,
          max_vendors: form.max_vendors,
          target_unit_price: form.target_unit_price.trim() && Number.isFinite(target) ? target : null,
          requirements: Object.keys(requirements).length ? requirements : undefined,
        },
        idempotencyKey,
      );
      toast('Campaign created', {
        variant: 'success',
        description: 'Nothing has been dialled. Review it and start when you are ready.',
      });
      router.push(`/voice/campaigns/${campaign.id}`);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  if (!canAct) {
    return (
      <>
        <PageHeader title="New voice campaign" description="Only buyers and administrators can create voice campaigns." />
        <ErrorBanner message="Your role cannot create voice campaigns." />
      </>
    );
  }

  return (
    <>
      <PageHeader
        eyebrow="AI voice procurement"
        title="New voice campaign"
        description="Choose the RFQ and the vendors the AI may call. Creating a campaign never dials anyone — starting it does."
        actions={
          <button type="button" className="vnd-btn-secondary" onClick={() => router.push('/voice')}>
            <ArrowLeft size={15} aria-hidden />
            Back
          </button>
        }
      />

      {error ? <ErrorBanner message={error} /> : null}
      {config ? <ProviderBanner config={config} /> : null}

      {loading ? (
        <div className="mt-4 space-y-4">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      ) : (
        <div className="mt-4 space-y-4">
          <SectionCard title="1. Requirement" description="The AI reads the RFQ item, quantity and deadline to the vendor.">
            <div className="grid gap-4 lg:grid-cols-[1fr_1fr]">
              <Field label="RFQ" htmlFor="voice-rfq" required>
                <select
                  id="voice-rfq"
                  className="vnd-select"
                  value={rfqId}
                  onChange={(event) => setRfqId(event.target.value)}
                >
                  {rfqs.length === 0 ? <option value="">No open RFQs</option> : null}
                  {rfqs.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.rfq_code} — {item.title}
                    </option>
                  ))}
                </select>
              </Field>
              {rfq ? (
                <dl className="grid grid-cols-2 gap-3 rounded-control border border-border bg-canvas p-3 text-[12px]">
                  <div>
                    <dt className="vnd-label">Item</dt>
                    <dd className="mt-0.5 text-[13px] text-ink">{rfq.item_name}</dd>
                  </div>
                  <div>
                    <dt className="vnd-label">Quantity</dt>
                    <dd className="vnd-num mt-0.5 text-[13px] text-ink">
                      {rfq.quantity} {rfq.unit}
                    </dd>
                  </div>
                  <div>
                    <dt className="vnd-label">Deadline</dt>
                    <dd className="mt-0.5 text-[13px] text-ink">{formatDate(rfq.deadline)}</dd>
                  </div>
                  <div>
                    <dt className="vnd-label">Target budget</dt>
                    <dd className="vnd-num mt-0.5 text-[13px] text-ink">
                      {rfq.target_budget ? formatMoney(rfq.target_budget, currency, { compact: true }) : '—'}
                    </dd>
                  </div>
                </dl>
              ) : null}
            </div>
          </SectionCard>

          <SectionCard
            title="2. Vendors the AI may call"
            description="Vendors without a phone number or without voice consent are excluded, with the reason shown."
            action={
              <span className="text-[12px] text-ink-secondary">
                {selected.length} of {form.max_vendors} selected · {eligibleCount} callable
              </span>
            }
          >
            {loadingVendors ? (
              <Skeleton className="h-40 w-full" />
            ) : (
              <DiscoveryTable vendors={vendors} selected={selected} onToggle={toggle} />
            )}
          </SectionCard>

          <SectionCard title="3. Negotiation brief" description="What the AI is allowed to aim for.">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Field label="Target unit price" htmlFor="target-price" hint="Optional. The AI negotiates towards it.">
                <input
                  id="target-price"
                  className="vnd-input vnd-num"
                  inputMode="decimal"
                  value={form.target_unit_price}
                  onChange={(event) => setForm((current) => ({ ...current, target_unit_price: event.target.value }))}
                  placeholder="1200"
                />
              </Field>
              <Field label="Language" htmlFor="voice-language">
                <select
                  id="voice-language"
                  className="vnd-select"
                  value={form.language}
                  onChange={(event) =>
                    setForm((current) => ({ ...current, language: event.target.value as typeof current.language }))
                  }
                >
                  {VOICE_LANGUAGES.map((language) => (
                    <option key={language.value} value={language.value}>
                      {language.label}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Maximum vendors" htmlFor="max-vendors">
                <input
                  id="max-vendors"
                  className="vnd-input vnd-num"
                  type="number"
                  min={1}
                  max={25}
                  value={form.max_vendors}
                  onChange={(event) =>
                    setForm((current) => ({ ...current, max_vendors: Math.max(1, Math.min(25, Number(event.target.value) || 1)) }))
                  }
                />
              </Field>
              <Field label="Delivery location" htmlFor="delivery-location">
                <input
                  id="delivery-location"
                  className="vnd-input"
                  value={form.delivery_location}
                  onChange={(event) => setForm((current) => ({ ...current, delivery_location: event.target.value }))}
                  placeholder="Bhopal, MP"
                  maxLength={120}
                />
              </Field>
              <Field label="Payment preference" htmlFor="payment-preference">
                <input
                  id="payment-preference"
                  className="vnd-input"
                  value={form.payment_preference}
                  onChange={(event) => setForm((current) => ({ ...current, payment_preference: event.target.value }))}
                  placeholder="30 days credit"
                  maxLength={120}
                />
              </Field>
              <Field label="Notes for the AI" htmlFor="voice-notes" className="sm:col-span-2">
                <input
                  id="voice-notes"
                  className="vnd-input"
                  value={form.notes}
                  onChange={(event) => setForm((current) => ({ ...current, notes: event.target.value }))}
                  placeholder="MTC required; ask for the mill test certificate"
                  maxLength={500}
                />
              </Field>
            </div>
          </SectionCard>

          <SectionCard title="4. Your number" description="The AI calls you here after the vendor has quoted.">
            <PhoneVerification
              verified={Boolean(user?.phone_verified_at)}
              phoneMasked={user?.phone_masked ?? null}
              onVerified={refreshSession}
            />
          </SectionCard>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-[12px] text-ink-secondary">
              Creating a campaign does not place any call. You will confirm again before dialling starts.
            </p>
            <Button
              icon={PhoneCall}
              onClick={() => void submit()}
              loading={submitting}
              disabled={!rfq || selected.length === 0 || !config?.enabled}
            >
              Create campaign
            </Button>
          </div>
        </div>
      )}
    </>
  );
}

export default function NewVoiceCampaignPage() {
  return (
    <Suspense fallback={<Skeleton className="h-64 w-full" />}>
      <NewCampaignForm />
    </Suspense>
  );
}
