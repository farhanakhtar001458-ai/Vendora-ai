'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { api, ApiError, storeSession } from '@/lib/api';
import { Button, Field } from '@/components/ui/primitives';
import { formatMoney } from '@/lib/format';

export default function RegisterPage() {
  const router = useRouter();
  const [form, setForm] = useState({
    org_name: '',
    gstin: '',
    full_name: '',
    email: '',
    password: '',
    approval_threshold_amount: 200000,
  });
  const [error, setError] = useState<string | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);

  function update<K extends keyof typeof form>(key: K, value: (typeof form)[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setFields({});
    setLoading(true);
    try {
      const session = await api.register({
        org_name: form.org_name.trim(),
        gstin: form.gstin.trim() || undefined,
        full_name: form.full_name.trim(),
        email: form.email.trim(),
        password: form.password,
        currency: 'INR',
        approval_threshold_amount: Number(form.approval_threshold_amount),
      });
      storeSession(session);
      router.replace('/dashboard');
    } catch (err) {
      const apiError = err as ApiError;
      setError(apiError.message);
      if (apiError.fields) setFields(apiError.fields);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div>
      <h1 className="text-[22px] font-semibold tracking-tight text-ink">Create your workspace</h1>
      <p className="mt-1 text-[13px] text-ink-secondary">
        You become the workspace admin. Add buyers and approvers from Settings.
      </p>

      <form onSubmit={onSubmit} className="mt-6 space-y-4" noValidate>
        {error ? (
          <div role="alert" className="rounded-control border border-danger-border bg-danger-soft px-3 py-2">
            <p className="text-[12px] font-medium text-danger">{error}</p>
          </div>
        ) : null}

        <Field label="Company name" htmlFor="org_name" required error={fields.org_name}>
          <input
            id="org_name"
            required
            value={form.org_name}
            onChange={(event) => update('org_name', event.target.value)}
            className="vnd-input"
            placeholder="Northforge Industries"
          />
        </Field>

        <div className="grid grid-cols-2 gap-3">
          <Field label="GSTIN" htmlFor="gstin" hint="Optional" error={fields.gstin}>
            <input
              id="gstin"
              value={form.gstin}
              onChange={(event) => update('gstin', event.target.value.toUpperCase())}
              className="vnd-input font-mono text-[13px] uppercase"
              placeholder="27AABCN1234F1Z5"
            />
          </Field>
          <Field
            label="Approval limit"
            htmlFor="threshold"
            hint={formatMoney(Number(form.approval_threshold_amount), 'INR')}
          >
            <input
              id="threshold"
              type="number"
              min={0}
              step={1000}
              value={form.approval_threshold_amount}
              onChange={(event) => update('approval_threshold_amount', Number(event.target.value))}
              className="vnd-input font-mono tabular-nums"
            />
          </Field>
        </div>

        <Field label="Your name" htmlFor="full_name" required error={fields.full_name}>
          <input
            id="full_name"
            required
            value={form.full_name}
            onChange={(event) => update('full_name', event.target.value)}
            className="vnd-input"
            placeholder="Aarav Mehta"
          />
        </Field>

        <Field label="Work email" htmlFor="email" required error={fields.email}>
          <input
            id="email"
            type="email"
            required
            autoComplete="email"
            value={form.email}
            onChange={(event) => update('email', event.target.value)}
            className="vnd-input"
            placeholder="you@company.com"
          />
        </Field>

        <Field label="Password" htmlFor="password" required hint="Minimum 8 characters" error={fields.password}>
          <input
            id="password"
            type="password"
            required
            minLength={8}
            autoComplete="new-password"
            value={form.password}
            onChange={(event) => update('password', event.target.value)}
            className="vnd-input"
            placeholder="••••••••"
          />
        </Field>

        <Button type="submit" loading={loading} className="w-full">
          {loading ? 'Creating workspace…' : 'Create workspace'}
        </Button>
      </form>

      <p className="mt-6 text-[12px] text-ink-secondary">
        Already have an account?{' '}
        <Link href="/login" className="font-medium text-accent hover:underline">
          Sign in
        </Link>
      </p>
    </div>
  );
}
