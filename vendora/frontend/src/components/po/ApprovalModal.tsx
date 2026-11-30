'use client';

import { AlertTriangle, ShieldCheck } from 'lucide-react';
import { useState } from 'react';
import { Button, Modal } from '@/components/ui/primitives';
import { formatMoney } from '@/lib/format';
import type { Organization, PurchaseOrderDetail, User } from '@/types/api';

export function ApprovalModal({
  open,
  onClose,
  detail,
  org,
  user,
  onConfirm,
  submitting,
}: {
  open: boolean;
  onClose: () => void;
  detail: PurchaseOrderDetail | null;
  org: Organization | null;
  user: User | null;
  onConfirm: () => void;
  submitting: boolean;
}) {
  const [confirmed, setConfirmed] = useState(false);

  if (!detail) return null;
  const { po, vendor, quote } = detail;
  const currency = org?.currency ?? 'INR';
  const aboveThreshold = org ? po.total_amount > org.approval_threshold_amount : false;
  const canSignOff = Boolean(user && (user.role === 'APPROVER' || user.role === 'ADMIN'));
  const blocked = !canSignOff;

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Approve purchase order"
      description="This is a binding commitment sent to the vendor as a GST-compliant PO."
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={submitting}>
            Cancel
          </Button>
          <Button
            icon={ShieldCheck}
            onClick={onConfirm}
            loading={submitting}
            disabled={!confirmed || blocked}
          >
            Approve & issue
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <dl className="rounded-card border border-border bg-canvas p-4 text-[12px]">
          <div className="flex justify-between gap-3 py-1">
            <dt className="text-ink-muted">PO number</dt>
            <dd className="vnd-num font-medium text-ink">{po.po_number}</dd>
          </div>
          <div className="flex justify-between gap-3 py-1">
            <dt className="text-ink-muted">Vendor</dt>
            <dd className="text-ink">{vendor.company_name}</dd>
          </div>
          <div className="flex justify-between gap-3 py-1">
            <dt className="text-ink-muted">RFQ</dt>
            <dd className="text-ink">
              {po.rfq_code} · {quote.delivery_days}d delivery · {quote.credit_days}d credit
            </dd>
          </div>
          <div className="mt-1 flex justify-between gap-3 border-t border-border pt-2">
            <dt className="text-ink-muted">Total payable</dt>
            <dd className="vnd-num text-[15px] font-semibold text-ink">
              {formatMoney(po.total_amount, currency, { decimals: 2 })}
            </dd>
          </div>
        </dl>

        {aboveThreshold ? (
          <div className="flex gap-2 rounded-control border border-warning-border bg-warning-soft px-3 py-2">
            <AlertTriangle size={14} className="mt-0.5 shrink-0 text-warning" aria-hidden />
            <p className="text-[11px] leading-5 text-ink-secondary">
              This PO exceeds your approval limit of{' '}
              <span className="vnd-num font-medium text-ink">
                {formatMoney(org?.approval_threshold_amount ?? 0, currency)}
              </span>
              . {canSignOff ? 'Your role may approve it; this escalation will be recorded in the audit trail.' : 'An APPROVER or ADMIN must sign off.'}
            </p>
          </div>
        ) : null}

        <label className="flex items-start gap-2 text-[12px] leading-5 text-ink-secondary">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(event) => setConfirmed(event.target.checked)}
            className="mt-1 h-3.5 w-3.5 rounded border-border accent-ink"
            disabled={blocked}
          />
          <span>
            I confirm the quantities, prices and GST on this order are correct and authorise issuing it to{' '}
            <span className="font-medium text-ink">{vendor.company_name}</span>.
          </span>
        </label>
      </div>
    </Modal>
  );
}
