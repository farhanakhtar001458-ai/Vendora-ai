'use client';

import { useEffect, useState } from 'react';
import {
  BadgeCheck,
  Banknote,
  Download,
  FileText,
  MessageSquare,
  Send,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { api } from '@/lib/api';
import { formatDateTime } from '@/lib/format';
import type { AuditLog } from '@/types/api';

const ICONS: Record<string, { icon: React.ElementType; tone: string; label: string }> = {
  RFQ_CREATED: { icon: FileText, tone: 'text-accent', label: 'RFQ created' },
  RFQ_UPDATED: { icon: FileText, tone: 'text-ink-secondary', label: 'RFQ updated' },
  RFQ_DISPATCHED: { icon: Send, tone: 'text-accent', label: 'RFQ dispatched' },
  RFQ_CANCELLED: { icon: XCircle, tone: 'text-danger', label: 'RFQ cancelled' },
  QUOTE_RECEIVED: { icon: MessageSquare, tone: 'text-ink-secondary', label: 'Quote received' },
  QUOTE_UPLOADED: { icon: Download, tone: 'text-ink-secondary', label: 'Quote uploaded' },
  QUOTE_PARSED: { icon: Sparkles, tone: 'text-accent', label: 'Quote parsed by AI' },
  QUOTE_REJECTED: { icon: XCircle, tone: 'text-danger', label: 'Quote rejected' },
  NEGOTIATION_DRAFTED: { icon: Sparkles, tone: 'text-warning', label: 'Counter-offer drafted' },
  NEGOTIATION_SENT: { icon: Send, tone: 'text-warning', label: 'Counter-offer sent' },
  PO_CREATED: { icon: Banknote, tone: 'text-ink-secondary', label: 'Purchase order created' },
  PO_APPROVED: { icon: ShieldCheck, tone: 'text-success', label: 'Purchase order approved' },
  PO_PDF_GENERATED: { icon: Download, tone: 'text-ink-secondary', label: 'PO document generated' },
  PO_ISSUED: { icon: BadgeCheck, tone: 'text-success', label: 'Purchase order issued' },
  PO_CANCELLED: { icon: XCircle, tone: 'text-danger', label: 'Purchase order cancelled' },
};

export function AuditTimeline({ entityId, entityType }: { entityId: string; entityType?: string }) {
  const [logs, setLogs] = useState<AuditLog[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .auditLogs({ entity_id: entityId, limit: 50 })
      .then((res) => {
        if (!cancelled) setLogs(res.items);
      })
      .catch(async () => {
        // Some events are logged against the parent entity (e.g. the RFQ) — fall back to a type filter.
        try {
          const res = await api.auditLogs({ entity_type: entityType, limit: 50 });
          if (!cancelled) setLogs(res.items);
        } catch (err) {
          if (!cancelled) setError((err as Error).message);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [entityId, entityType]);

  if (error) return <p className="text-[12px] text-ink-muted">Audit trail unavailable.</p>;
  if (!logs) {
    return (
      <ol className="space-y-3">
        {Array.from({ length: 4 }).map((_, index) => (
          <li key={index} className="flex gap-3">
            <div className="vnd-skeleton h-6 w-6 rounded-full" />
            <div className="flex-1 space-y-1.5">
              <div className="vnd-skeleton h-3 w-40" />
              <div className="vnd-skeleton h-2.5 w-24" />
            </div>
          </li>
        ))}
      </ol>
    );
  }
  if (logs.length === 0) return <p className="text-[12px] text-ink-muted">No events recorded yet.</p>;

  return (
    <ol className="relative space-y-0">
      {logs.map((log, index) => {
        const meta = ICONS[log.action] ?? { icon: FileText, tone: 'text-ink-muted', label: log.action.replace(/_/g, ' ').toLowerCase() };
        const Icon = meta.icon;
        return (
          <li key={log.id} className="relative flex gap-3 pb-4 last:pb-0">
            {index < logs.length - 1 ? (
              <span className="absolute left-[11px] top-6 h-full w-px bg-border" aria-hidden />
            ) : null}
            <span className="relative z-10 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-border bg-surface">
              <Icon size={12} className={meta.tone} aria-hidden />
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-[12px] font-medium capitalize text-ink">{meta.label}</p>
              <p className="text-[11px] text-ink-muted">
                {log.user_name ?? 'System'} · {formatDateTime(log.created_at)}
              </p>
              {log.metadata && Object.keys(log.metadata).length > 0 ? (
                <p className="vnd-num mt-0.5 truncate text-[10px] text-ink-muted" title={JSON.stringify(log.metadata)}>
                  {Object.entries(log.metadata)
                    .filter(([, value]) => value !== null && typeof value !== 'object')
                    .slice(0, 3)
                    .map(([key, value]) => `${key}: ${String(value)}`)
                    .join(' · ')}
                </p>
              ) : null}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
