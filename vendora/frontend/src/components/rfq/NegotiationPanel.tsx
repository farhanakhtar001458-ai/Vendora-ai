'use client';

import { useState } from 'react';
import { Mail, MessageCircle, Send, Sparkles, Wand2 } from 'lucide-react';
import { Button, SectionCard, StatusPill } from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api, ApiError } from '@/lib/api';
import { formatMoney, relativeTime } from '@/lib/format';
import { cn } from '@/lib/cn';
import type { NegotiationDraft, Tone } from '@/types/api';

export function NegotiationPanel({
  rfqId,
  drafts,
  currency,
  onDraft,
  onSent,
  canDraft,
  devMode,
}: {
  rfqId: string;
  drafts: NegotiationDraft[];
  currency: string;
  onDraft: (drafts: NegotiationDraft[]) => void;
  onSent: (draft: NegotiationDraft) => void;
  canDraft: boolean;
  devMode: boolean;
}) {
  const { toast } = useToast();
  const [tone, setTone] = useState<Tone>('ENGLISH');
  const [drafting, setDrafting] = useState(false);
  const [sendingId, setSendingId] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [buffer, setBuffer] = useState<{ subject: string; body: string }>({ subject: '', body: '' });

  async function draft() {
    setDrafting(true);
    try {
      const res = await api.draftNegotiations(rfqId, { tone, top_n: 3 });
      onDraft(res.drafts ?? []);
      toast(res.drafts?.length ? `${res.drafts.length} counter-offer draft(s) ready for review` : 'No drafts generated', {
        variant: res.drafts?.length ? 'success' : 'info',
      });
    } catch (err) {
      const apiError = err as ApiError;
      toast('Drafting failed', { variant: 'error', description: apiError.message });
    } finally {
      setDrafting(false);
    }
  }

  async function save(draft: NegotiationDraft) {
    try {
      const updated = await api.updateNegotiation(draft.id, {
        subject: buffer.subject,
        message_body: buffer.body,
      });
      onSent(updated);
      setEditing(null);
      toast('Draft updated', { variant: 'success' });
    } catch (err) {
      toast('Could not save draft', { variant: 'error', description: (err as Error).message });
    }
  }

  async function send(draft: NegotiationDraft) {
    setSendingId(draft.id);
    try {
      const sent = await api.sendNegotiation(draft.id);
      onSent(sent);
      toast(`Counter-offer sent to ${draft.vendor_name}`, {
        variant: 'success',
        description: 'Logged to the audit trail. Track their reply as a new quote.',
      });
    } catch (err) {
      toast('Send failed', { variant: 'error', description: (err as Error).message });
    } finally {
      setSendingId(null);
    }
  }

  return (
    <SectionCard
      title="Negotiation"
      description="AI-drafted counter-offers. Nothing is sent until you click send."
      action={
        canDraft ? (
          <div className="flex items-center gap-1.5">
            <div className="flex rounded-control border border-border p-0.5">
              {(['ENGLISH', 'HINGLISH'] as Tone[]).map((option) => (
                <button
                  key={option}
                  type="button"
                  onClick={() => setTone(option)}
                  className={cn(
                    'rounded px-2 py-1 text-[11px] font-medium transition-colors',
                    tone === option ? 'bg-ink text-white' : 'text-ink-secondary hover:bg-canvas',
                  )}
                >
                  {option === 'ENGLISH' ? 'English' : 'Hinglish'}
                </button>
              ))}
            </div>
            <Button variant="secondary" icon={Wand2} onClick={() => void draft()} loading={drafting}>
              Draft
            </Button>
          </div>
        ) : (
          <span className="text-[11px] text-ink-muted">Read-only for your role</span>
        )
      }
      bodyClassName=""
    >
      {drafts.length === 0 ? (
        <div className="px-5 py-10 text-center">
          <Sparkles size={18} className="mx-auto text-ink-muted" aria-hidden />
          <p className="mt-2 text-[13px] font-medium text-ink">No counter-offers drafted</p>
          <p className="mx-auto mt-1 max-w-sm text-[12px] text-ink-secondary">
            Once you have at least two quotes, draft a polite ask for a better price — grounded in the
            best landed cost, never below your floor.
          </p>
        </div>
      ) : (
        <ul className="divide-y divide-border">
          {drafts.map((item) => {
            const isEditing = editing === item.id;
            return (
              <li key={item.id} className="px-5 py-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-[13px] font-medium text-ink">{item.vendor_name}</p>
                      <StatusPill label={item.status} tone={item.status === 'SENT' ? 'accent' : item.status === 'ACCEPTED' ? 'success' : 'neutral'} />
                      <span className="inline-flex items-center gap-1 text-[11px] text-ink-muted">
                        {item.channel === 'WHATSAPP' ? <MessageCircle size={11} aria-hidden /> : <Mail size={11} aria-hidden />}
                        {item.tone === 'HINGLISH' ? 'Hinglish' : 'English'}
                      </span>
                    </div>
                    {item.target_price !== null ? (
                      <p className="vnd-num mt-0.5 text-[11px] text-ink-secondary">
                        Target {formatMoney(item.target_price, currency, { decimals: 2 })} / unit
                      </p>
                    ) : null}
                  </div>
                  <div className="flex items-center gap-1.5">
                    {item.status === 'DRAFTED' ? (
                      <>
                        <Button
                          variant="ghost"
                          onClick={() => {
                            setEditing(isEditing ? null : item.id);
                            setBuffer({ subject: item.subject, body: item.message_body });
                          }}
                        >
                          {isEditing ? 'Close' : 'Edit'}
                        </Button>
                        <Button
                          icon={Send}
                          loading={sendingId === item.id}
                          onClick={() => void send(item)}
                          disabled={!canDraft}
                        >
                          Send
                        </Button>
                      </>
                    ) : (
                      <span className="text-[11px] text-ink-muted">
                        {item.sent_at ? `Sent ${relativeTime(item.sent_at)}` : item.status.toLowerCase()}
                      </span>
                    )}
                  </div>
                </div>

                {isEditing ? (
                  <div className="mt-3 space-y-2">
                    <input
                      value={buffer.subject}
                      onChange={(event) => setBuffer({ ...buffer, subject: event.target.value })}
                      className="vnd-input"
                      aria-label="Subject"
                    />
                    <textarea
                      value={buffer.body}
                      onChange={(event) => setBuffer({ ...buffer, body: event.target.value })}
                      rows={7}
                      className="vnd-textarea text-[13px]"
                      aria-label="Message body"
                    />
                    <div className="flex justify-end gap-2">
                      <Button variant="secondary" onClick={() => setEditing(null)}>
                        Discard
                      </Button>
                      <Button onClick={() => void save(item)}>Save draft</Button>
                    </div>
                  </div>
                ) : (
                  <details className="group mt-2">
                    <summary className="cursor-pointer list-none text-[12px] font-medium text-accent">
                      {item.subject}
                    </summary>
                    <pre className="mt-2 whitespace-pre-wrap rounded-control border border-border bg-canvas p-3 font-sans text-[12px] leading-6 text-ink-secondary">
                      {item.message_body}
                    </pre>
                  </details>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {drafts.some((d) => d.status === 'SENT') && devMode ? (
        <p className="border-t border-border px-5 py-2.5 text-[11px] text-ink-muted">
          Vendor replied? Use <span className="font-medium text-ink-secondary">Simulate vendor reply</span> to
          ingest their response and re-rank the matrix.
        </p>
      ) : null}
    </SectionCard>
  );
}
