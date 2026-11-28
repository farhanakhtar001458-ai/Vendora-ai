'use client';

import { Suspense, useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { ArrowRight } from 'lucide-react';
import { api, ApiError, storeSession } from '@/lib/api';
import { Button, Field } from '@/components/ui/primitives';

const DEMO_ACCOUNTS = [
  { email: 'admin@northforge.example', label: 'Admin' },
  { email: 'buyer@northforge.example', label: 'Buyer' },
  { email: 'approver@northforge.example', label: 'Approver' },
];

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = searchParams.get('next');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const session = await api.login(email.trim(), password);
      storeSession(session);
      router.replace(nextPath && nextPath.startsWith('/') ? nextPath : '/dashboard');
    } catch (err) {
      const apiError = err as ApiError;
      setError(
        apiError.status === 0 || apiError.code === 'NETWORK_ERROR'
          ? 'Cannot reach the Vendora API. Is the backend running?'
          : apiError.message,
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <div>
      <h1 className="text-[22px] font-semibold tracking-tight text-ink">Sign in to Vendora</h1>
      <p className="mt-1 text-[13px] text-ink-secondary">
        Use your workspace credentials, or load a demo role below.
      </p>

      <form onSubmit={onSubmit} className="mt-6 space-y-4" noValidate>
        {error ? (
          <div role="alert" className="rounded-control border border-danger-border bg-danger-soft px-3 py-2">
            <p className="text-[12px] font-medium text-danger">{error}</p>
          </div>
        ) : null}

        <Field label="Work email" htmlFor="email" required>
          <input
            id="email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            className="vnd-input"
            placeholder="you@company.com"
          />
        </Field>

        <Field label="Password" htmlFor="password" required>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className="vnd-input"
            placeholder="••••••••"
          />
        </Field>

        <Button type="submit" loading={loading} className="w-full" icon={ArrowRight}>
          {loading ? 'Signing in…' : 'Sign in'}
        </Button>
      </form>

      <div className="mt-6 rounded-card border border-border bg-surface p-3">
        <p className="vnd-label mb-2">Demo workspace · password Vendora@2026</p>
        <div className="flex flex-wrap gap-1.5">
          {DEMO_ACCOUNTS.map((account) => (
            <button
              key={account.email}
              type="button"
              onClick={() => {
                setEmail(account.email);
                setPassword('Vendora@2026');
                setError(null);
              }}
              className="vnd-btn-secondary h-7 px-2 text-[11px]"
            >
              {account.label}
            </button>
          ))}
        </div>
      </div>

      <p className="mt-6 text-[12px] text-ink-secondary">
        New workspace?{' '}
        <Link href="/register" className="font-medium text-accent hover:underline">
          Create your organisation
        </Link>
      </p>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={<div className="vnd-skeleton h-64 w-full" />}>
      <LoginForm />
    </Suspense>
  );
}
