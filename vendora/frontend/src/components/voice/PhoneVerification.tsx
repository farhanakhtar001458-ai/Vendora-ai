'use client';

import { useState } from 'react';
import { CheckCircle2, Phone } from 'lucide-react';
import { Button, Field } from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api } from '@/lib/api';

/**
 * Buyer phone verification. The AI calls this number, so it must be verified with a
 * one-time code before any campaign can be started.
 */
export function PhoneVerification({
  verified,
  phoneMasked,
  onVerified,
}: {
  verified: boolean;
  phoneMasked: string | null;
  onVerified: () => void | Promise<void>;
}) {
  const { toast } = useToast();
  const [phone, setPhone] = useState('');
  const [code, setCode] = useState('');
  const [requested, setRequested] = useState(false);
  const [debugCode, setDebugCode] = useState<string | null>(null);
  const [busy, setBusy] = useState<'request' | 'verify' | null>(null);

  async function request() {
    setBusy('request');
    try {
      const result = await api.voice.requestPhoneVerification(phone.trim());
      setRequested(true);
      setDebugCode(result.debug_code ?? null);
      toast('Verification code sent', {
        variant: 'success',
        description: `Sent to ${result.phone_masked}. The code expires in ${Math.round(result.expires_in_seconds / 60)} minutes.`,
      });
    } catch (err) {
      toast('Could not send the code', { variant: 'error', description: (err as Error).message });
    } finally {
      setBusy(null);
    }
  }

  async function verify() {
    setBusy('verify');
    try {
      const result = await api.voice.verifyPhone(code.trim());
      toast('Phone verified', { variant: 'success', description: `${result.phone_masked} can now receive buyer calls.` });
      setRequested(false);
      setCode('');
      setDebugCode(null);
      await onVerified();
    } catch (err) {
      toast('Verification failed', { variant: 'error', description: (err as Error).message });
    } finally {
      setBusy(null);
    }
  }

  if (verified) {
    return (
      <div className="flex items-center gap-2 rounded-control border border-success-border bg-success-soft px-3 py-2 text-[13px] text-success">
        <CheckCircle2 size={15} aria-hidden />
        <span>
          Buyer number verified: <strong className="vnd-num font-medium">{phoneMasked ?? 'on file'}</strong>
        </span>
      </div>
    );
  }

  return (
    <div className="space-y-3 rounded-control border border-border bg-canvas p-3">
      <p className="text-[13px] text-ink-secondary">
        The AI calls you on this number to ask for approval. Verify it before starting a campaign.
      </p>
      <div className="grid gap-3 sm:grid-cols-[1fr_auto]">
        <Field label="Mobile number" htmlFor="buyer-phone" hint="10-digit Indian mobile or +country code.">
          <div className="relative">
            <Phone size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-muted" aria-hidden />
            <input
              id="buyer-phone"
              className="vnd-input pl-8"
              value={phone}
              onChange={(event) => setPhone(event.target.value)}
              placeholder="98200 22002"
              autoComplete="tel"
              maxLength={24}
            />
          </div>
        </Field>
        <div className="flex items-end">
          <Button variant="secondary" onClick={() => void request()} loading={busy === 'request'} disabled={phone.trim().length < 6}>
            Send code
          </Button>
        </div>
      </div>
      {requested ? (
        <div className="grid gap-3 sm:grid-cols-[1fr_auto]">
          <Field
            label="6-digit code"
            htmlFor="buyer-code"
            hint={debugCode ? `Sandbox delivery — your code is ${debugCode}` : 'Check your phone.'}
          >
            <input
              id="buyer-code"
              className="vnd-input vnd-num"
              value={code}
              onChange={(event) => setCode(event.target.value)}
              inputMode="numeric"
              maxLength={8}
              placeholder="123456"
            />
          </Field>
          <div className="flex items-end">
            <Button onClick={() => void verify()} loading={busy === 'verify'} disabled={code.trim().length < 4}>
              Verify
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
