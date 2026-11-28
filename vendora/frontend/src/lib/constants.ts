import type { RfqStatus, QuoteStatus, PoStatus, UserRole, DispatchChannel, NegotiationStatus } from '@/types/api';

export const RFQ_STATUS_STYLES: Record<RfqStatus, string> = {
  DRAFT: 'vnd-pill-neutral',
  DISPATCHED: 'vnd-pill-accent',
  COLLECTING_QUOTES: 'vnd-pill-accent',
  UNDER_REVIEW: 'vnd-pill-warning',
  NEGOTIATING: 'vnd-pill-warning',
  APPROVED: 'vnd-pill-success',
  PO_ISSUED: 'vnd-pill-success',
  CLOSED: 'vnd-pill-neutral',
  CANCELLED: 'vnd-pill-danger',
};

export const RFQ_STATUS_LABELS: Record<RfqStatus, string> = {
  DRAFT: 'Draft',
  DISPATCHED: 'Dispatched',
  COLLECTING_QUOTES: 'Collecting quotes',
  UNDER_REVIEW: 'Under review',
  NEGOTIATING: 'Negotiating',
  APPROVED: 'Approved',
  PO_ISSUED: 'PO issued',
  CLOSED: 'Closed',
  CANCELLED: 'Cancelled',
};

export const QUOTE_STATUS_STYLES: Record<QuoteStatus, string> = {
  RECEIVED: 'vnd-pill-neutral',
  PARSED: 'vnd-pill-accent',
  PARSING_FAILED: 'vnd-pill-danger',
  SHORTLISTED: 'vnd-pill-accent',
  REJECTED: 'vnd-pill-danger',
  SELECTED: 'vnd-pill-success',
};

export const PO_STATUS_STYLES: Record<PoStatus, string> = {
  PENDING_APPROVAL: 'vnd-pill-warning',
  APPROVED: 'vnd-pill-success',
  ISSUED: 'vnd-pill-success',
  CANCELLED: 'vnd-pill-danger',
};

export const PO_STATUS_LABELS: Record<PoStatus, string> = {
  PENDING_APPROVAL: 'Pending approval',
  APPROVED: 'Approved',
  ISSUED: 'Issued',
  CANCELLED: 'Cancelled',
};

export const NEGOTIATION_STATUS_STYLES: Record<NegotiationStatus, string> = {
  DRAFTED: 'vnd-pill-neutral',
  SENT: 'vnd-pill-accent',
  ACCEPTED: 'vnd-pill-success',
  DECLINED: 'vnd-pill-danger',
  CANCELLED: 'vnd-pill-neutral',
};

export const ROLE_STYLES: Record<UserRole, string> = {
  ADMIN: 'vnd-pill-accent',
  BUYER: 'vnd-pill-neutral',
  APPROVER: 'vnd-pill-success',
};

export const ROLE_DESCRIPTION: Record<UserRole, string> = {
  ADMIN: 'Full access: settings, team, vendors, RFQs and approvals.',
  BUYER: 'Creates vendors and RFQs, uploads quotes, drafts counter-offers.',
  APPROVER: 'Reviews quotes and approves purchase orders.',
};

export const CHANNEL_LABELS: Record<DispatchChannel, string> = {
  EMAIL: 'Email',
  WHATSAPP: 'WhatsApp',
  BOTH: 'Email + WhatsApp',
  MANUAL: 'Manual upload',
};

export const UNITS = [
  'NOS',
  'KG',
  'MT',
  'LTR',
  'MTR',
  'BOX',
  'ROLL',
  'SET',
  'PCS',
  'BAG',
  'SQF',
  'HRS',
] as const;

export const VENDOR_CATEGORIES = [
  'Raw Material',
  'Packaging',
  'Components',
  'Services',
  'Logistics',
  'MRO',
  'Consumables',
] as const;

export const GST_RATES = [0, 5, 12, 18, 28] as const;

/** Confidence thresholds that colour AI parse results. */
export const CONFIDENCE_HIGH = 0.85;
export const CONFIDENCE_LOW = 0.6;
