/**
 * AI voice procurement — response shapes returned by `/api/v1/voice-procurement/*`.
 *
 * The backend builds these as plain dictionaries (`app/services/voice_service.py`).
 * Phone numbers only ever appear masked (`phone_masked`).
 */

export type VoiceCampaignStatus =
  | 'DRAFT'
  | 'READY'
  | 'RUNNING'
  | 'PAUSED'
  | 'COMPLETED'
  | 'CANCELLED'
  | 'FAILED';

export type VoiceCallStatus =
  | 'PENDING'
  | 'INITIATING'
  | 'RINGING_VENDOR'
  | 'VENDOR_CONNECTED'
  | 'AI_NEGOTIATING'
  | 'WAITING_FOR_BUYER'
  | 'CALLING_BUYER'
  | 'BUYER_CONNECTED'
  | 'CONFERENCE_ACTIVE'
  | 'COMPLETED'
  | 'FAILED'
  | 'CANCELLED'
  | 'CALLBACK_REQUIRED';

export type VoiceConferenceStatus =
  | 'CREATED'
  | 'VENDOR_ON_HOLD'
  | 'CALLING_BUYER'
  | 'BUYER_JOINED'
  | 'ACTIVE'
  | 'COMPLETED'
  | 'FAILED'
  | 'CANCELLED';

export type VoiceParticipantType = 'AI_AGENT' | 'VENDOR' | 'BUYER' | 'SYSTEM';

export type VoiceParticipantStatus =
  | 'PENDING'
  | 'DIALING'
  | 'RINGING'
  | 'CONNECTED'
  | 'ON_HOLD'
  | 'DISCONNECTED'
  | 'FAILED';

export type VoiceBuyerDecision = 'PENDING' | 'APPROVED' | 'DECLINED' | 'CALL_LATER' | 'REJECTED';

export type VoiceQuotationStatus =
  | 'DRAFT'
  | 'VENDOR_CLAIMED'
  | 'NEGOTIATED'
  | 'VERIFIED'
  | 'REJECTED'
  | 'SUPERSEDED';

export type VoiceLanguage = 'en-IN' | 'hi-IN' | 'hinglish';

export interface VoiceConfig {
  enabled: boolean;
  provider: string;
  is_mock: boolean;
  ready: boolean;
  missing_credentials: string[];
  speech_mode: string;
  language: string;
  agent_name: string;
  recording_enabled: boolean;
  recording_consent_required: boolean;
  live_transcription_enabled: boolean;
  capabilities: {
    speech_turns: boolean;
    media_stream: boolean;
    hold: boolean;
    conference: boolean;
    recording: boolean;
    vendor_hold_during_buyer_call: boolean;
  };
  limits: {
    max_concurrent_calls: number;
    max_call_attempts: number;
    daily_call_limit: number;
    campaign_start_limit_per_hour: number;
    hold_timeout_seconds: number;
    call_timeout_seconds: number;
    retry_delay_seconds: number;
  };
  calling_window: { timezone: string; start_hour: number; end_hour: number; open: boolean };
  data_retention_days: number;
  statuses: VoiceCallStatus[];
}

export interface DiscoveredVendor {
  vendor_id: string;
  company_name: string;
  contact_name: string | null;
  category: string | null;
  city: string | null;
  rating: number | null;
  avg_delivery_days: number | null;
  min_order_quantity: string | null;
  availability_status: string | null;
  phone_masked: string | null;
  voice_consent: boolean;
  score: number;
  reasons: string[];
  eligible: boolean;
  exclusion_reason: string | null;
}

export interface DiscoveryResponse {
  items: DiscoveredVendor[];
  total: number;
  eligible: number;
}

export interface VoiceCampaign {
  id: string;
  rfq_id: string;
  status: VoiceCampaignStatus;
  language: string;
  agent_name: string;
  buyer_phone_masked: string | null;
  buyer_phone_verified: boolean;
  max_vendors: number;
  vendors: DiscoveredVendor[];
  requirements: Record<string, unknown>;
  target_unit_price: string | null;
  started_at: string | null;
  paused_at: string | null;
  completed_at: string | null;
  cancelled_at: string | null;
  cancel_reason: string | null;
  summary: Record<string, unknown>;
  created_at: string;
}

export interface VoiceConference {
  id: string;
  status: VoiceConferenceStatus;
  provider_conference_id: string | null;
  ai_enabled: boolean;
  ai_muted: boolean;
  hold_started_at: string | null;
  hold_deadline_at: string | null;
  buyer_joined_at: string | null;
  ended_at: string | null;
  end_reason: string | null;
  failure_reason: string | null;
}

export interface VoiceParticipant {
  id: string;
  type: VoiceParticipantType;
  status: VoiceParticipantStatus;
  phone_masked: string | null;
  is_muted: boolean;
  is_on_hold: boolean;
  connected_at: string | null;
  disconnected_at: string | null;
}

export interface NegotiationEvent {
  type: string;
  field: string;
  previous: string | null;
  new: string | null;
  proposed_by: string;
  accepted: boolean | null;
  at: string;
}

export interface NegotiationOutcome {
  rounds?: number;
  final_unit_price?: string | null;
  target_unit_price?: string | null;
  events?: NegotiationEvent[];
}

export interface ProcurementSummary {
  rfq?: { id: string; rfq_code: string; item_name: string; quantity: string; unit: string };
  vendor?: { id: string; company_name: string };
  quotation?: Record<string, unknown> | null;
  negotiation?: { events: NegotiationEvent[]; rounds: number };
  buyer?: { decision: string; decision_at: string | null; approved_conference_join: boolean };
  conference?: { status: string; started_at: string | null; ended_at: string | null; ai_enabled: boolean } | null;
  transcript?: { utterances: number };
  call?: {
    status: string;
    outcome: string | null;
    duration_seconds: number | null;
    is_simulated: boolean;
  };
  purchase_order?: { created: boolean; note: string };
  generated_at?: string;
}

export interface VoiceCall {
  id: string;
  campaign_id: string;
  rfq_id: string;
  vendor_id: string;
  vendor_name: string | null;
  status: VoiceCallStatus;
  provider: string;
  is_simulated: boolean;
  attempt_number: number;
  max_attempts: number;
  vendor_phone_masked: string | null;
  buyer_phone_masked: string | null;
  vendor_connected_at: string | null;
  hold_started_at: string | null;
  hold_deadline_at: string | null;
  buyer_called_at: string | null;
  buyer_connected_at: string | null;
  conference_started_at: string | null;
  ended_at: string | null;
  duration_seconds: number | null;
  failure_code: string | null;
  failure_reason: string | null;
  outcome: string | null;
  buyer_decision: VoiceBuyerDecision;
  buyer_decision_at: string | null;
  buyer_decision_notes: string | null;
  recording_consent: string;
  negotiation_outcome: NegotiationOutcome;
  procurement_summary: ProcurementSummary;
  transcript_summary: string | null;
  next_retry_at: string | null;
  conference: VoiceConference | null;
  participants: VoiceParticipant[];
  created_at: string;
}

export interface VoiceCampaignDetail extends VoiceCampaign {
  rfq: {
    id: string;
    rfq_code: string;
    title: string;
    item_name: string;
    quantity: string;
    unit: string;
    deadline: string | null;
    status: string;
  };
  calls: VoiceCall[];
}

export interface QuotationClaim {
  field: string;
  value: unknown;
  evidence: string;
  confidence: number;
  source: string;
  captured_at: string;
}

export interface VoiceQuotation {
  id: string;
  rfq_id: string;
  vendor_id: string;
  call_id: string | null;
  version: number;
  is_latest: boolean;
  status: VoiceQuotationStatus;
  source: string;
  currency: string;
  unit: string | null;
  unit_price: string | null;
  quantity: string | null;
  gst_percent: string | null;
  freight_cost: string | null;
  other_charges: string | null;
  delivery_days: number | null;
  warranty_months: number | null;
  payment_terms: string | null;
  moq: string | null;
  certification: string | null;
  negotiable: boolean | null;
  bulk_discount_available: boolean | null;
  bulk_discount_details: string | null;
  taxes_included: boolean | null;
  total_price: string | null;
  credit_days: number | null;
  other_charges_description: string | null;
  known_total: string | null;
  not_provided: string[];
  claims: QuotationClaim[];
  verified: Record<string, string>;
  extraction_confidence: string | null;
  quote_id: string | null;
  created_at: string;
}

export interface TranscriptLine {
  id: string;
  sequence: number;
  speaker: VoiceParticipantType;
  text: string;
  language: string;
  confidence: number | null;
  source: string;
  created_at: string;
}

export interface ManualNegotiationResult {
  id: string;
  event_type: string;
  field_name: string;
  previous_value: string | null;
  new_value: string | null;
  proposed_by: string;
  accepted: boolean | null;
  quotation: VoiceQuotation;
}

export interface VoiceDashboard {
  kpis: Array<{ key: string; label: string; value: number }>;
  status_counts: Record<VoiceCallStatus, number>;
  recent_calls: VoiceCall[];
  config: VoiceConfig;
}

export interface PhoneVerificationRequest {
  phone_masked: string;
  expires_in_seconds: number;
  delivery: string;
  /** Only present outside production with mock delivery — shown as a hint in the UI. */
  debug_code?: string | null;
}

export interface PhoneVerificationResult {
  verified: boolean;
  phone_masked: string;
  campaigns_ready: number;
}

export type ComparisonCriterionKey = 'unit_price' | 'known_total' | 'delivery_days' | 'warranty_months';

export interface ComparisonComponent {
  label: string;
  value: string | null;
  weight: number;
  score: number | null;
  weighted: number | null;
  status: 'evaluated' | 'not_provided';
}

export interface ComparisonVendor {
  vendor_id: string;
  vendor_name: string;
  call_id: string | null;
  quotation_id: string | null;
  values: Record<string, string | null>;
  missing: string[];
  is_simulated: boolean;
  components: Record<ComparisonCriterionKey, ComparisonComponent>;
  coverage: number;
  overall_score: number | null;
}

export interface VoiceComparison {
  criteria: Array<{ key: ComparisonCriterionKey; label: string; higher_is_better: boolean }>;
  weights: Record<ComparisonCriterionKey, number>;
  vendors: ComparisonVendor[];
  rankings: Record<ComparisonCriterionKey, Array<{ rank: number; vendor_id: string; vendor_name: string; value: string }>>;
  overall_ranking: Array<{
    rank: number;
    vendor_id: string;
    vendor_name: string;
    overall_score: number | null;
    coverage: number;
    missing: string[];
  }>;
  vendors_with_incomplete_data: string[];
  recommended_vendor_id: string | null;
  requires_buyer_decision: boolean;
  note: string;
  rfq_id: string;
  rfq_code: string;
  includes_simulated: boolean;
}

export interface VoiceRfqSummary {
  rfq: {
    id: string;
    rfq_code: string;
    title: string;
    item_name: string;
    quantity: string;
    unit: string;
    status: string;
  };
  requirements: Record<string, unknown>;
  target_unit_price: string | null;
  calls: ProcurementSummary[];
  quotations: VoiceQuotation[];
  purchase_orders_created?: number;
}
