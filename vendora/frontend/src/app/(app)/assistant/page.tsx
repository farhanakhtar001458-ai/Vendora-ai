'use client';

import * as React from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { motion, AnimatePresence } from 'framer-motion';
import {
  AlertTriangle,
  Bot,
  GitCompare,
  Loader2,
  Mic,
  MicOff,
  Send,
  Sparkles,
  Trash2,
  User,
} from 'lucide-react';
import { BentoCard, BentoCardHeader } from '@/components/ui/BentoCard';
import { VendorAvatar } from '@/components/ui/VendorAvatar';
import { api, streamSse } from '@/lib/api';
import { cn } from '@/lib/cn';
import type { Vendor } from '@/types/api';

type Role = 'user' | 'assistant';

interface ChatTurn {
  id: string;
  role: Role;
  content: string;
}

const SUGGESTED_PROMPTS = [
  'Find the best vendors for stainless steel hardware',
  'Which vendors have the fastest delivery lead times?',
  'Compare the top-rated vendors in Pune',
  'Draft a message to ask for a bulk discount',
];

const fadeUp = {
  initial: { opacity: 0, y: 8 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.3, ease: [0.32, 0.72, 0, 1] as const },
};

export default function AssistantPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialQuery = searchParams.get('q') ?? '';

  const [turns, setTurns] = React.useState<ChatTurn[]>([
    {
      id: 'welcome',
      role: 'assistant',
      content:
        "Hi! I'm Vendora's AI sourcing assistant. Tell me what you're buying, and I'll find matching vendors, compare options and help you negotiate — in real time.",
    },
  ]);
  const [input, setInput] = React.useState(initialQuery);
  const [streaming, setStreaming] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [matchedVendors, setMatchedVendors] = React.useState<Vendor[]>([]);
  const [comparing, setComparing] = React.useState(false);
  const [comparison, setComparison] = React.useState<Awaited<ReturnType<typeof api.assistantCompare>>['comparison'] | null>(null);
  const [listening, setListening] = React.useState(false);
  const [voiceSupported, setVoiceSupported] = React.useState(false);
  const recognitionRef = React.useRef<{ abort: () => void } | null>(null);
  type SpeechRecognitionLike = {
    lang: string;
    interimResults: boolean;
    continuous: boolean;
    start: () => void;
    abort: () => void;
    onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
    onerror: (() => void) | null;
    onend: (() => void) | null;
  };
  const scrollRef = React.useRef<HTMLDivElement>(null);
  const abortRef = React.useRef<AbortController | null>(null);

  React.useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [turns, streaming]);

  React.useEffect(() => {
    // SpeechRecognition is only available in some browsers.
    setVoiceSupported(
      typeof window !== 'undefined' &&
        ((window as unknown as { SpeechRecognition?: unknown }).SpeechRecognition != null ||
          (window as unknown as { webkitSpeechRecognition?: unknown }).webkitSpeechRecognition != null),
    );
  }, []);

  const send = React.useCallback(
    async (raw: string) => {
      const message = raw.trim();
      if (!message || streaming) return;
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      const history = turns
        .filter((t) => t.id !== 'welcome')
        .map(({ role, content }) => ({ role, content }));

      setTurns((current) => [
        ...current,
        { id: `u-${Date.now()}`, role: 'user', content: message },
        { id: `a-${Date.now()}`, role: 'assistant', content: '' },
      ]);
      setError(null);
      setStreaming(true);
      setInput('');

      try {
        const final = await streamSse<{ matched_vendors?: number }>(
          '/assistant/chat',
          { messages: [...history, { role: 'user', content: message }], context: null },
          (delta) => {
            setTurns((current) =>
              current.map((turn) =>
                turn.role === 'assistant' ? { ...turn, content: turn.content + delta } : turn,
              ),
            );
          },
          controller.signal,
        );
        if (final.matched_vendors) {
          const vendors = await api.listVendors({ limit: 6, include_archived: false });
          setMatchedVendors(
            [...vendors.items].sort((a, b) => b.rating - a.rating).slice(0, final.matched_vendors),
          );
        }
      } catch (err) {
        if ((err as Error).name === 'AbortError') {
          // Keep whatever was streamed so far.
        } else {
          setError((err as Error).message);
          setTurns((current) =>
            current.map((turn) =>
              turn.role === 'assistant' && turn.content === ''
                ? { ...turn, content: 'Something went wrong while contacting the AI. Please try again.' }
                : turn,
            ),
          );
        }
      } finally {
        setStreaming(false);
        abortRef.current = null;
      }
    },
    [streaming, turns],
  );

  const startVoice = React.useCallback(() => {
    if (listening) {
      recognitionRef.current?.abort();
      return;
    }
    const Ctor =
      (window as unknown as { SpeechRecognition?: new () => SpeechRecognitionLike }).SpeechRecognition ??
      (window as unknown as { webkitSpeechRecognition?: new () => SpeechRecognitionLike }).webkitSpeechRecognition;
    if (!Ctor) return;
    const recognition = new Ctor();
    recognition.lang = 'en-IN';
    recognition.interimResults = true;
    recognition.continuous = false;
    recognition.onresult = (event) => {
      const transcript = Array.from(event.results)
        .map((result) => result[0]?.transcript ?? '')
        .join('');
      setInput(transcript);
    };
    recognition.onerror = () => setListening(false);
    recognition.onend = () => setListening(false);
    recognition.start();
    recognitionRef.current = recognition;
    setListening(true);
  }, [listening]);

  const runCompare = React.useCallback(async () => {
    if (matchedVendors.length < 2) return;
    setComparing(true);
    setError(null);
    try {
      const result = await api.assistantCompare({
        vendor_ids: matchedVendors.slice(0, 4).map((v) => v.id),
        context: 'Compare these vendors for a sourcing decision.',
      });
      setComparison(result.comparison);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setComparing(false);
    }
  }, [matchedVendors]);

  const lastAssistantId = React.useMemo(() => {
    const last = [...turns].reverse().find((t) => t.role === 'assistant');
    return last?.id;
  }, [turns]);

  return (
    <div className="mx-auto flex min-h-[calc(100vh-7rem)] max-w-[1100px] flex-col gap-4 pb-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="vnd-label mb-1.5">AI Sourcing</p>
          <h1 className="vnd-page-title flex items-center gap-2">
            <span className="vnd-ai-glow flex h-8 w-8 items-center justify-center rounded-xl text-white">
              <Bot size={17} aria-hidden />
            </span>
            AI Assistant
          </h1>
          <p className="mt-1.5 text-[13px] text-ink-secondary">
            Powered by your real model — it searches live vendor data and drafts sourcing decisions.
          </p>
        </div>
        {turns.length > 1 ? (
          <button
            type="button"
            onClick={() => {
              setTurns([
                {
                  id: 'welcome',
                  role: 'assistant',
                  content: "Let's start fresh — what are you sourcing today?",
                },
              ]);
              setMatchedVendors([]);
              setComparison(null);
            }}
            className="vnd-btn-secondary h-9"
          >
            <Trash2 size={14} aria-hidden /> New chat
          </button>
        ) : null}
      </div>

      <div className="grid min-h-0 flex-1 gap-4 lg:grid-cols-[1fr_300px]">
        {/* ---- Chat ---- */}
        <div className="flex min-h-0 flex-col rounded-card border border-border bg-surface">
          <div ref={scrollRef} className="flex-1 space-y-5 overflow-y-auto p-5">
            <AnimatePresence initial={false}>
              {turns.map((turn) => (
                <motion.div
                  key={turn.id}
                  variants={fadeUp}
                  initial="initial"
                  animate="animate"
                  className={cn('flex gap-3', turn.role === 'user' && 'flex-row-reverse')}
                >
                  <span
                    className={cn(
                      'flex h-8 w-8 shrink-0 items-center justify-center rounded-xl',
                      turn.role === 'assistant'
                        ? 'vnd-ai-glow text-white'
                        : 'bg-brand/15 text-brand',
                    )}
                  >
                    {turn.role === 'assistant' ? <Bot size={16} aria-hidden /> : <User size={16} aria-hidden />}
                  </span>
                  <div
                    className={cn(
                      'max-w-[80%] rounded-2xl border px-4 py-2.5 text-[13.5px] leading-relaxed whitespace-pre-wrap',
                      turn.role === 'user'
                        ? 'border-brand/30 bg-brand/10'
                        : 'border-border bg-surface-2',
                    )}
                  >
                    {turn.content ||
                      (streaming && turn.id === lastAssistantId ? (
                        <span className="inline-flex items-center gap-1.5 py-1 text-ink-muted">
                          <span className="inline-flex gap-0.5">
                            {[0, 1, 2].map((i) => (
                              <span
                                key={i}
                                className="h-1.5 w-1.5 animate-bounce rounded-full bg-ink-muted"
                                style={{ animationDelay: `${i * 0.12}s` }}
                              />
                            ))}
                          </span>
                          thinking…
                        </span>
                      ) : null)}
                  </div>
                </motion.div>
              ))}
            </AnimatePresence>

            {error ? (
              <div className="flex items-center gap-2 rounded-control border border-danger/30 bg-danger/10 px-3 py-2 text-[12px] text-danger">
                <AlertTriangle size={14} aria-hidden /> {error}
              </div>
            ) : null}
          </div>

          {matchedVendors.length ? (
            <div className="border-t border-border px-5 py-3">
              <div className="mb-2 flex items-center justify-between">
                <span className="text-[11px] font-medium text-ink-muted">
                  {matchedVendors.length} vendors matched
                </span>
                <button type="button" onClick={() => void runCompare()} disabled={comparing} className="vnd-btn-secondary h-7 text-[11px]">
                  {comparing ? <Loader2 size={12} className="animate-spin" aria-hidden /> : <GitCompare size={12} aria-hidden />}
                  {comparing ? 'Comparing' : 'Compare'}
                </button>
              </div>
              <div className="flex flex-wrap gap-2">
                {matchedVendors.map((vendor) => (
                  <Link
                    key={vendor.id}
                    href={`/vendors?vendor=${vendor.id}`}
                    className="inline-flex items-center gap-2 rounded-control border border-border bg-surface-2 py-1 pl-1 pr-2.5 text-[11px] transition-colors hover:border-brand/40"
                  >
                    <VendorAvatar name={vendor.company_name} size={20} />
                    <span className="font-medium">{vendor.company_name}</span>
                    <span className="text-warning">★ {vendor.rating.toFixed(1)}</span>
                  </Link>
                ))}
              </div>
            </div>
          ) : null}

          {/* Compose */}
          <div className="border-t border-border p-4">
            <div className="flex items-end gap-2 rounded-control border border-border bg-surface-2 p-2 transition-colors focus-within:border-brand/40">
              <textarea
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    void send(input);
                  }
                }}
                rows={1}
                placeholder="Ask about vendors, quotations or negotiation strategy…"
                className="max-h-40 flex-1 resize-none bg-transparent px-1.5 py-1.5 text-[13.5px] leading-relaxed placeholder:text-ink-muted focus:outline-none"
                aria-label="Ask the AI assistant"
              />
              {voiceSupported ? (
                <button
                  type="button"
                  onClick={startVoice}
                  aria-label={listening ? 'Stop voice input' : 'Start voice input'}
                  className={cn(
                    'flex h-9 w-9 shrink-0 items-center justify-center rounded-control transition-colors',
                    listening
                      ? 'bg-danger/15 text-danger'
                      : 'text-ink-muted hover:bg-surface hover:text-ink',
                  )}
                >
                  {listening ? <MicOff size={15} aria-hidden /> : <Mic size={15} aria-hidden />}
                </button>
              ) : null}
              <button
                type="button"
                onClick={() => void send(input)}
                disabled={streaming || !input.trim()}
                className="vnd-btn-primary h-9 w-9 shrink-0 p-0"
                aria-label="Send message"
              >
                <Send size={15} aria-hidden />
              </button>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {SUGGESTED_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => void send(prompt)}
                  disabled={streaming}
                  className="rounded-full border border-border bg-surface-2 px-2.5 py-1 text-[11px] text-ink-secondary transition-colors hover:border-brand/30 hover:text-ink disabled:opacity-50"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* ---- Side panel ---- */}
        <div className="hidden min-h-0 flex-col gap-4 overflow-y-auto lg:flex">
          <BentoCard accent="accent">
            <BentoCardHeader icon={Sparkles} title="How it works" />
            <ul className="space-y-2 text-[12px] text-ink-secondary">
              <li className="flex gap-2">
                <span className="vnd-num shrink-0 font-semibold text-accent">1</span>
                Describe what you need — the assistant searches live vendor data.
              </li>
              <li className="flex gap-2">
                <span className="vnd-num shrink-0 font-semibold text-accent">2</span>
                Matched vendors appear as chips; run an AI comparison.
              </li>
              <li className="flex gap-2">
                <span className="vnd-num shrink-0 font-semibold text-accent">3</span>
                Start an AI phone call or open a profile to continue.
              </li>
            </ul>
          </BentoCard>

          {comparison ? (
            <BentoCard accent="brand">
              <BentoCardHeader icon={GitCompare} title="AI comparison" description={`${comparison.table.length} vendors`} />
              <p className="mb-3 text-[12px] leading-relaxed text-ink-secondary">{comparison.summary}</p>
              <div className="space-y-3">
                {comparison.table.map((entry) => (
                  <div key={entry.vendor_name} className="rounded-control border border-border bg-surface-2 p-3">
                    <div className="mb-1.5 flex items-center justify-between">
                      <span className="text-[12.5px] font-semibold">{entry.vendor_name}</span>
                      <span className="vnd-num text-[11px] text-warning">★ {Number(entry.rating).toFixed(1)}</span>
                    </div>
                    <p className="text-[11.5px] text-success">+ {entry.strengths.join(', ')}</p>
                    <p className="mt-1 text-[11.5px] text-ink-muted">→ {entry.considerations.join(', ')}</p>
                    {entry.recommendation ? (
                      <p className="mt-1.5 text-[11.5px] font-medium text-brand">{entry.recommendation}</p>
                    ) : null}
                  </div>
                ))}
              </div>
              {comparison.best_for ? (
                <p className="mt-3 rounded-control border border-accent/20 bg-accent/5 px-3 py-2 text-[11.5px] text-ink-secondary">
                  <span className="font-semibold text-accent">Best for:</span> {comparison.best_for}
                </p>
              ) : null}
            </BentoCard>
          ) : (
            <BentoCard>
              <BentoCardHeader icon={GitCompare} title="Vendor comparison" />
              <p className="text-[12px] text-ink-muted">
                Run a chat that matches vendors, then hit <span className="font-medium">Compare</span> to get an AI-generated
                side-by-side assessment of strengths, considerations and recommendations.
              </p>
            </BentoCard>
          )}

          <BentoCard accent="brand">
            <BentoCardHeader icon={Bot} title="Need a call?" description="Let the AI agent talk to vendors" />
            <button
              type="button"
              onClick={() => router.push('/calls')}
              className="vnd-btn-secondary w-full justify-center"
            >
              Open AI calls
            </button>
          </BentoCard>
        </div>
      </div>
    </div>
  );
}
