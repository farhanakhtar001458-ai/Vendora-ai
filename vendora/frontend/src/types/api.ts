/**
 * Vendora API types — mirrors docs/api_contract.md (LOCKED CONTRACT).
 * Do not fork these shapes inside components; extend here instead.
 */

export type UserRole = 'ADMIN' | 'BUYER' | 'APPROVER';

export type RfqStatus =
  | 'DRAFT'
  | 'DISPATCHED'
  | 'COLLECTING_QUOTES'
  | 'UNDER_REVIEW'
  | 'NEGOTIATING'
  | 'APPROVED'
  | 'PO_ISSUED'
  | 'CLOSED'
  | 'CANCELLED';

export type QuoteStatus =
  | 'RECEIVED'
  | 'PARSED'
  | 'PARSING_FAILED'
  | 'SHORTLISTED'
  | 'REJECTED'
  | 'SELECTED';

export type NegotiationStatus = 'DRAFTED' | 'SENT' | 'ACCEPTED' | 'DECLINED' | 'CANCELLED';
export type PoStatus = 'PENDING_APPROVAL' | 'APPROVED' | 'ISSUED' | 'CANCELLED';
export type DispatchChannel = 'EMAIL' | 'WHATSAPP' | 'BOTH' | 'MANUAL';
export type DispatchStatus = 'PENDING' | 'SENT' | 'FAILED' | 'RECEIVED';
export type Tone = 'ENGLISH' | 'HINGLISH';

export interface Organization {
  id: string;
  name: string;
  gstin: string | null;
  address: string | null;
  approval_threshold_amount: number;
  currency: string;
  created_at: string;
}

export interface User {
  id: string;
  org_id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface AuthSession {
  access_token: string;
  refresh_token: string;
  token_type: 'bearer';
  expires_in: number;
  user: User;
  organization: Organization;
}

export interface Vendor {
  id: string;
  org_id: string;
  company_name: string;
  contact_name: string | null;
  email: string | null;
  whatsapp_number: string | null;
  gstin: string | null;
  category: string | null;
  city: string | null;
  rating: number;
  avg_delivery_days: number;
  is_archived: boolean;
  created_at: string;
}

export interface Rfq {
  id: string;
  org_id: string;
  created_by: string;
  created_by_name: string;
  rfq_code: string;
  title: string;
  item_name: string;
  quantity: number;
  unit: string;
  specs: string | null;
  target_budget: number | null;
  deadline: string;
  status: RfqStatus;
  dispatched_at: string | null;
  created_at: string;
  vendor_count: number;
  quote_count: number;
  lowest_landed_cost: number | null;
  target_currency: string;
}

export interface RfqVendor {
  id: string;
  vendor_id: string;
  vendor_name: string;
  vendor_email: string | null;
  vendor_whatsapp: string | null;
  dispatch_channel: DispatchChannel;
  dispatch_status: DispatchStatus;
  dispatched_at: string | null;
  last_error: string | null;
}

export interface Anomaly {
  code:
    | 'MISSING_GST'
    | 'HIGH_FREIGHT'
    | 'DELIVERY_PAST_DEADLINE'
    | 'OVER_TARGET_BUDGET'
    | 'LEAD_TIME_TIGHT'
    | 'LOW_CONFIDENCE'
    | 'MISSING_FIELD'
    | 'UNIT_MISMATCH'
    | string;
  severity: 'danger' | 'warning';
  message: string;
}

export interface Quote {
  id: string;
  org_id: string;
  rfq_id: string;
  vendor_id: string;
  vendor_name: string;
  vendor_rating: number | null;
  unit_price: number;
  quantity?: number | null;
  gst_percent: number;
  freight_cost: number;
  subtotal: number;
  gst_amount: number;
  total_landed_cost: number;
  credit_days: number;
  delivery_days: number;
  validity_date: string | null;
  ai_score: number;
  confidence_score: number;
  anomalies: Anomaly[];
  raw_text: string | null;
  raw_file_key: string | null;
  raw_file_name: string | null;
  has_file: boolean;
  status: QuoteStatus;
  source_channel: DispatchChannel;
  created_at: string;
}

export interface ScoreBreakdown {
  cost: number;
  delivery: number;
  rating: number;
  credit: number;
}

export interface ComparisonRow {
  quote_id: string;
  vendor_id: string;
  vendor_name: string;
  vendor_rating: number;
  unit_price: number;
  quantity: number;
  freight_cost: number;
  gst_percent: number;
  gst_amount: number;
  total_landed_cost: number;
  credit_days: number;
  delivery_days: number;
  validity_date: string | null;
  ai_score: number;
  confidence_score: number;
  anomalies: Anomaly[];
  rank: number;
  is_lowest_landed_cost: boolean;
  is_best_score: boolean;
  savings_vs_highest: number;
  scores: ScoreBreakdown;
}

export interface Comparison {
  rfq: Rfq;
  rows: ComparisonRow[];
  lowest_landed_cost: number | null;
  highest_landed_cost: number | null;
  potential_savings: number;
  savings_percent: number;
  target_budget: number | null;
  weights: { landed_cost: number; delivery: number; rating: number; credit: number };
}

export interface NegotiationDraft {
  id: string;
  org_id: string;
  rfq_id: string;
  quote_id: string;
  vendor_id: string;
  vendor_name: string;
  channel: DispatchChannel;
  tone: Tone;
  subject: string;
  message_body: string;
  target_price: number | null;
  status: NegotiationStatus;
  sent_at: string | null;
  created_at: string;
}

export interface PurchaseOrder {
  id: string;
  org_id: string;
  po_number: string;
  rfq_id: string;
  rfq_code: string;
  rfq_title: string;
  winning_quote_id: string;
  vendor_id: string;
  vendor_name: string;
  total_amount: number;
  status: PoStatus;
  pdf_storage_key: string | null;
  has_pdf: boolean;
  approved_by: string | null;
  approved_by_name: string | null;
  approved_at: string | null;
  created_at: string;
}

export interface AuditLog {
  id: string;
  org_id: string;
  user_id: string | null;
  user_name: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  metadata: Record<string, unknown>;
  ip_address: string | null;
  created_at: string;
}

export interface DashboardSummary {
  active_rfqs: number;
  quotes_received: number;
  pending_approvals: number;
  total_po_value: number;
  approved_po_count: number;
  avg_savings_percent: number;
  savings_amount: number;
  vendors_count: number;
  currency: string;
  avg_quote_confidence: number;
  status_breakdown: Partial<Record<RfqStatus, number>>;
  savings_series: Array<{ label: string; saved: number }>;
  recent_rfqs: Rfq[];
  pending_approval_items: Array<{
    po_id: string;
    po_number: string;
    rfq_code: string;
    vendor_name: string;
    total_amount: number;
    created_at: string;
    status: PoStatus;
  }>;
}

export interface RfqDetail {
  rfq: Rfq;
  vendors: RfqVendor[];
  quotes: Quote[];
}

export interface PoQuote {
  id: string;
  vendor_id: string;
  vendor_name: string;
  unit_price: number;
  gst_percent: number;
  freight_cost: number;
  subtotal: number;
  gst_amount: number;
  total_landed_cost: number;
  credit_days: number;
  delivery_days: number;
  validity_date: string | null;
  ai_score: number;
  confidence_score: number;
  raw_file_name: string | null;
}

export interface PoVendor {
  id: string;
  company_name: string;
  contact_name: string | null;
  email: string | null;
  whatsapp_number: string | null;
  gstin: string | null;
  city: string | null;
  category: string | null;
  rating: number;
}

export interface PoRfq {
  id: string;
  rfq_code: string;
  title: string;
  item_name: string;
  quantity: number;
  unit: string;
  deadline: string;
  specs: string | null;
}

export interface PurchaseOrderDetail {
  po: PurchaseOrder;
  quote: PoQuote;
  vendor: PoVendor;
  rfq: PoRfq;
}

export interface ApiMeta {
  name: string;
  version: string;
  api_version: string;
  currency_default: string;
  features: {
    mock_ai: boolean;
    mock_external: boolean;
    storage_backend: string;
    dev_simulator: boolean;
    max_upload_mb: number;
    approval_workflow: boolean;
    negotiation_tones: string[];
    email_provider?: string;
  };
}

export interface ListEnvelope<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface ApiErrorBody {
  detail: string;
  code?: string;
  fields?: Record<string, string> | null;
}

/* ---- AI assistant ------------------------------------------------------- */

export interface AssistantMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface VendorBrief {
  id: string;
  company_name: string;
  category: string | null;
  city: string | null;
  rating: number;
  avg_delivery_days: number;
  contact_name: string | null;
}

export interface ComparisonEntry {
  vendor_name: string;
  rating: number;
  strengths: string[];
  considerations: string[];
  recommendation: string;
}

export interface VendorComparison {
  summary: string;
  table: ComparisonEntry[];
  best_for?: string;
}

/* ---- AI phone agent ---------------------------------------------------- */

export type CallStatus = 'QUEUED' | 'RINGING' | 'ACTIVE' | 'COMPLETED' | 'FAILED' | 'CANCELLED';

export interface CallSession {
  id: string;
  vendor_id: string;
  vendor_name: string;
  vendor_rating: number;
  status: CallStatus;
  script: string | null;
  summary: string | null;
  extracted_quote: Record<string, unknown>;
  negotiation_status: string;
  duration_seconds: number;
  provider: string;
  error: string | null;
  started_at: string;
  ended_at: string | null;
  transcript_count: number;
}

export interface CallDetail extends CallSession {
  transcripts: Array<{ speaker: 'AI' | 'VENDOR' | 'SYSTEM'; content: string; created_at: string }>;
}

export interface CallProviderStatus {
  ok: boolean;
  provider: string;
  configured: boolean;
}
