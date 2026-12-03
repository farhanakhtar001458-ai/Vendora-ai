/**
 * Labels, tones and small helpers for the AI voice procurement UI.
 *
 * Every status shown to a user comes from the API; nothing here is invented. The stepper
 * groups the 13 call states into the five stages a buyer actually follows.
 */

import type {
  ComparisonCriterionKey,
  VoiceBuyerDecision,
  VoiceCallStatus,
  VoiceCampaignStatus,
  VoiceConferenceStatus,
  VoiceParticipantStatus,
  VoiceParticipantType,
  VoiceQuotationStatus,
} from '@/types/voice';

type Tone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger';

export const CALL_STATUS_LABELS: Record<VoiceCallStatus, string> = {
  PENDING: 'Queued',
  INITIATING: 'Dialling vendor',
  RINGING_VENDOR: 'Vendor ringing',
  VENDOR_CONNECTED: 'Vendor answered',
  AI_NEGOTIATING: 'AI negotiating',
  WAITING_FOR_BUYER: 'Vendor on hold — buyer needed',
  CALLING_BUYER: 'Calling buyer',
  BUYER_CONNECTED: 'Buyer answered',
  CONFERENCE_ACTIVE: '3-way conference live',
  COMPLETED: 'Completed',
  FAILED: 'Failed',
  CANCELLED: 'Cancelled',
  CALLBACK_REQUIRED: 'Callback required',
};

export const CALL_STATUS_TONES: Record<VoiceCallStatus, Tone> = {
  PENDING: 'neutral',
  INITIATING: 'accent',
  RINGING_VENDOR: 'accent',
  VENDOR_CONNECTED: 'accent',
  AI_NEGOTIATING: 'accent',
  WAITING_FOR_BUYER: 'warning',
  CALLING_BUYER: 'accent',
  BUYER_CONNECTED: 'accent',
  CONFERENCE_ACTIVE: 'success',
  COMPLETED: 'success',
  FAILED: 'danger',
  CANCELLED: 'neutral',
  CALLBACK_REQUIRED: 'warning',
};

export const TERMINAL_CALL_STATUSES: VoiceCallStatus[] = ['COMPLETED', 'FAILED', 'CANCELLED', 'CALLBACK_REQUIRED'];

export function isTerminalCallStatus(status: VoiceCallStatus): boolean {
  return TERMINAL_CALL_STATUSES.includes(status);
}

export function isActiveCallStatus(status: VoiceCallStatus): boolean {
  return !isTerminalCallStatus(status);
}

export const CAMPAIGN_STATUS_LABELS: Record<VoiceCampaignStatus, string> = {
  DRAFT: 'Draft',
  READY: 'Ready to start',
  RUNNING: 'Running',
  PAUSED: 'Paused',
  COMPLETED: 'Completed',
  CANCELLED: 'Cancelled',
  FAILED: 'Failed',
};

export const CAMPAIGN_STATUS_TONES: Record<VoiceCampaignStatus, Tone> = {
  DRAFT: 'neutral',
  READY: 'accent',
  RUNNING: 'success',
  PAUSED: 'warning',
  COMPLETED: 'success',
  CANCELLED: 'neutral',
  FAILED: 'danger',
};

export const CONFERENCE_STATUS_LABELS: Record<VoiceConferenceStatus, string> = {
  CREATED: 'Bridge created',
  VENDOR_ON_HOLD: 'Vendor holding',
  CALLING_BUYER: 'Calling buyer',
  BUYER_JOINED: 'Buyer joined',
  ACTIVE: 'Live',
  COMPLETED: 'Completed',
  FAILED: 'Failed',
  CANCELLED: 'Cancelled',
};

export const PARTICIPANT_LABELS: Record<VoiceParticipantType, string> = {
  AI_AGENT: 'AI agent',
  VENDOR: 'Vendor',
  BUYER: 'Buyer',
  SYSTEM: 'System',
};

export const PARTICIPANT_STATUS_LABELS: Record<VoiceParticipantStatus, string> = {
  PENDING: 'Pending',
  DIALING: 'Dialling',
  RINGING: 'Ringing',
  CONNECTED: 'Connected',
  ON_HOLD: 'On hold',
  DISCONNECTED: 'Disconnected',
  FAILED: 'Failed',
};

export const BUYER_DECISION_LABELS: Record<VoiceBuyerDecision, string> = {
  PENDING: 'Not asked yet',
  APPROVED: 'Approved',
  DECLINED: 'Declined',
  CALL_LATER: 'Call later',
  REJECTED: 'Rejected',
};

export const BUYER_DECISION_TONES: Record<VoiceBuyerDecision, Tone> = {
  PENDING: 'neutral',
  APPROVED: 'success',
  DECLINED: 'danger',
  CALL_LATER: 'warning',
  REJECTED: 'danger',
};

export const QUOTATION_STATUS_LABELS: Record<VoiceQuotationStatus, string> = {
  DRAFT: 'Draft',
  VENDOR_CLAIMED: 'Vendor claim — not verified',
  NEGOTIATED: 'Negotiated — not verified',
  VERIFIED: 'Verified',
  REJECTED: 'Rejected',
  SUPERSEDED: 'Superseded',
};

export const QUOTATION_STATUS_TONES: Record<VoiceQuotationStatus, Tone> = {
  DRAFT: 'neutral',
  VENDOR_CLAIMED: 'warning',
  NEGOTIATED: 'warning',
  VERIFIED: 'success',
  REJECTED: 'danger',
  SUPERSEDED: 'neutral',
};

/** The five stages of a call, each made of one or more backend states. */
export const CALL_STAGES: Array<{ key: string; label: string; statuses: VoiceCallStatus[] }> = [
  { key: 'vendor', label: 'Call vendor', statuses: ['PENDING', 'INITIATING', 'RINGING_VENDOR', 'VENDOR_CONNECTED'] },
  { key: 'negotiate', label: 'AI negotiates', statuses: ['AI_NEGOTIATING'] },
  { key: 'hold', label: 'Vendor on hold', statuses: ['WAITING_FOR_BUYER'] },
  { key: 'buyer', label: 'Call buyer', statuses: ['CALLING_BUYER', 'BUYER_CONNECTED'] },
  { key: 'conference', label: '3-way conference', statuses: ['CONFERENCE_ACTIVE'] },
];

export function callStageIndex(status: VoiceCallStatus): number {
  const index = CALL_STAGES.findIndex((stage) => stage.statuses.includes(status));
  return index === -1 ? CALL_STAGES.length : index;
}

/** Quotation fields shown in the structured table, in the order a buyer reads them. */
export const QUOTATION_FIELDS: Array<{ key: string; label: string; kind: 'money' | 'number' | 'text' | 'boolean' }> = [
  { key: 'unit_price', label: 'Unit price', kind: 'money' },
  { key: 'quantity', label: 'Quantity', kind: 'number' },
  { key: 'gst_percent', label: 'GST %', kind: 'number' },
  { key: 'freight_cost', label: 'Freight / delivery cost', kind: 'money' },
  { key: 'other_charges', label: 'Other charges', kind: 'money' },
  { key: 'taxes_included', label: 'Taxes included', kind: 'boolean' },
  { key: 'delivery_days', label: 'Delivery time (days)', kind: 'number' },
  { key: 'warranty_months', label: 'Warranty (months)', kind: 'number' },
  { key: 'payment_terms', label: 'Payment terms', kind: 'text' },
  { key: 'credit_days', label: 'Credit (days)', kind: 'number' },
  { key: 'moq', label: 'Minimum order quantity', kind: 'number' },
  { key: 'certification', label: 'Certification', kind: 'text' },
  { key: 'negotiable', label: 'Negotiable', kind: 'boolean' },
  { key: 'bulk_discount_available', label: 'Bulk discount', kind: 'boolean' },
];

export const FIELD_LABELS: Record<string, string> = Object.fromEntries(
  QUOTATION_FIELDS.map((field) => [field.key, field.label]),
);

export const COMPARISON_CRITERIA: Array<{ key: ComparisonCriterionKey; label: string; hint: string }> = [
  { key: 'unit_price', label: 'Unit price', hint: 'Lower is better' },
  { key: 'known_total', label: 'Known total', hint: 'Lower is better; blank when a cost component is missing' },
  { key: 'delivery_days', label: 'Delivery time', hint: 'Lower is better' },
  { key: 'warranty_months', label: 'Warranty', hint: 'Higher is better' },
];

export const NEGOTIATION_EVENT_LABELS: Record<string, string> = {
  PRICE_PROPOSED: 'Price proposed',
  PRICE_AGREED: 'Price agreed',
  QUANTITY_CHANGED: 'Quantity changed',
  DELIVERY_CHANGED: 'Delivery changed',
  PAYMENT_CHANGED: 'Payment changed',
  WARRANTY_CHANGED: 'Warranty changed',
  OTHER_TERM_CHANGED: 'Other term changed',
};

export const NEGOTIATION_FIELDS: Array<{ key: string; label: string }> = [
  { key: 'unit_price', label: 'Unit price' },
  { key: 'quantity', label: 'Quantity' },
  { key: 'gst_percent', label: 'GST %' },
  { key: 'freight_cost', label: 'Freight / delivery cost' },
  { key: 'other_charges', label: 'Other charges' },
  { key: 'delivery_days', label: 'Delivery time (days)' },
  { key: 'warranty_months', label: 'Warranty (months)' },
  { key: 'credit_days', label: 'Credit (days)' },
  { key: 'payment_terms', label: 'Payment terms' },
  { key: 'moq', label: 'Minimum order quantity' },
];

export const VOICE_LANGUAGES: Array<{ value: 'en-IN' | 'hi-IN' | 'hinglish'; label: string }> = [
  { value: 'en-IN', label: 'English (India)' },
  { value: 'hi-IN', label: 'Hindi' },
  { value: 'hinglish', label: 'Hinglish' },
];

/** Seconds left until an ISO timestamp; `null` when unknown or already past. */
export function secondsUntil(value: string | null | undefined): number | null {
  if (!value) return null;
  const target = new Date(value).getTime();
  if (Number.isNaN(target)) return null;
  const remaining = Math.round((target - Date.now()) / 1000);
  return remaining > 0 ? remaining : null;
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return '—';
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  return minutes > 0 ? `${minutes}m ${String(rest).padStart(2, '0')}s` : `${rest}s`;
}

/**
 * Script used by the "Simulate" button (mock provider only). It quotes every field a
 * real vendor would, and deliberately leaves two fields unsaid so the UI shows
 * "Not provided" instead of a zero.
 */
export const DEMO_VENDOR_SCRIPT: string[] = [
  'Yes, this is the vendor. You may record the call.',
  'Yes we can supply. Unit price is Rs 1,250 per piece, GST 18% extra, delivery within 7 days, warranty 12 months, payment 30 days credit, 500 pieces.',
  'Freight is Rs 2,000. Minimum order is 100 pieces.',
  'We are ISO 9001 certified. The price is negotiable.',
  'Bulk discount is available.',
  "I don't know about other charges or taxes.",
  'Yes, that is correct.',
  'Our best price is Rs 1,200 per piece.',
  'That is final.',
];

export const DEMO_BUYER_REPLY = 'Yes, I approve. Connect the vendor.';

/** Deterministic idempotency key for one campaign-creation form session. */
export function newIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID();
  return `voice-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}
