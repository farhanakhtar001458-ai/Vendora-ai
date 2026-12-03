/**
 * Vendora API client — the single HTTP boundary for the whole frontend.
 *
 * Rules (see docs/api_contract.md §4):
 *  - Tokens live in localStorage (`vendora.access_token` / `vendora.refresh_token`).
 *  - Every request attaches `Authorization: Bearer`.
 *  - A single 401 triggers one refresh + replay; a second 401 clears the session.
 *  - Errors are normalised to `ApiError` (code/detail/fields) for UI rendering.
 *  - All URLs are relative (`/api/v1/...`). `next.config.mjs` rewrites `/api/*`
 *    to the FastAPI backend, so the browser never needs to know the backend host.
 */

import type {
  AuditLog,
  AuthSession,
  Comparison,
  DashboardSummary,
  ListEnvelope,
  NegotiationDraft,
  Organization,
  PurchaseOrder,
  ApiMeta,
  PurchaseOrderDetail,
  Quote,
  Rfq,
  RfqDetail,
  RfqStatus,
  Tone,
  User,
  UserRole,
  Vendor,
} from '@/types/api';
import type {
  ComparisonCriterionKey,
  DiscoveredVendor,
  DiscoveryResponse,
  ManualNegotiationResult,
  PhoneVerificationRequest,
  PhoneVerificationResult,
  TranscriptLine,
  VoiceCall,
  VoiceCampaign,
  VoiceCampaignDetail,
  VoiceComparison,
  VoiceConfig,
  VoiceDashboard,
  VoiceQuotation,
  VoiceRfqSummary,
} from '@/types/voice';

export const ACCESS_TOKEN_KEY = 'vendora.access_token';
export const REFRESH_TOKEN_KEY = 'vendora.refresh_token';

const RAW_API_BASE = (process.env.NEXT_PUBLIC_API_URL ?? '').replace(/\/$/, '');
const API_BASE = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(RAW_API_BASE) ? '' : RAW_API_BASE;
const API_PREFIX = '/api/v1';

/** Direct backend base (only used when NEXT_PUBLIC_API_URL points at a non-localhost host). */
export function backendBase(): string {
  return API_BASE;
}

/* -------------------------------------------------------------------------- */
/* Token + session storage                                                    */
/* -------------------------------------------------------------------------- */

export function getAccessToken(): string | null {
  if (typeof window === 'undefined') return null;
  return window.localStorage.getItem(ACCESS_TOKEN_KEY);
}

export function getRefreshToken(): string | null {
  if (typeof window === 'undefined') return null;
  return window.localStorage.getItem(REFRESH_TOKEN_KEY);
}

export function storeSession(session: AuthSession): void {
  if (typeof window === 'undefined') return;
  window.localStorage.setItem(ACCESS_TOKEN_KEY, session.access_token);
  window.localStorage.setItem(REFRESH_TOKEN_KEY, session.refresh_token);
  window.localStorage.setItem('vendora.user', JSON.stringify(session.user));
  window.localStorage.setItem('vendora.org', JSON.stringify(session.organization));
  window.dispatchEvent(new Event('vendora:session'));
}

export function clearSession(): void {
  if (typeof window === 'undefined') return;
  [ACCESS_TOKEN_KEY, REFRESH_TOKEN_KEY, 'vendora.user', 'vendora.org'].forEach((k) =>
    window.localStorage.removeItem(k),
  );
  window.dispatchEvent(new Event('vendora:session'));
}

export function cachedUser(): User | null {
  if (typeof window === 'undefined') return null;
  const raw = window.localStorage.getItem('vendora.user');
  if (!raw) return null;
  try {
    return JSON.parse(raw) as User;
  } catch {
    return null;
  }
}

export function cachedOrg(): Organization | null {
  if (typeof window === 'undefined') return null;
  const raw = window.localStorage.getItem('vendora.org');
  if (!raw) return null;
  try {
    return JSON.parse(raw) as Organization;
  } catch {
    return null;
  }
}

/* -------------------------------------------------------------------------- */
/* Errors                                                                     */
/* -------------------------------------------------------------------------- */

export class ApiError extends Error {
  status: number;
  code: string;
  fields?: Record<string, string> | null;

  constructor(status: number, detail: string, code = 'REQUEST_FAILED', fields?: Record<string, string> | null) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.fields = fields ?? null;
  }

  get isAuthError(): boolean {
    return this.status === 401;
  }

  get isForbidden(): boolean {
    return this.status === 403;
  }
}

async function parseError(res: Response): Promise<ApiError> {
  let detail = `Request failed (${res.status})`;
  let code = `HTTP_${res.status}`;
  let fields: Record<string, string> | null = null;
  try {
    const body = await res.json();
    if (typeof body?.detail === 'string') detail = body.detail;
    else if (Array.isArray(body?.detail) && body.detail[0]?.msg) {
      detail = body.detail.map((d: { msg: string }) => d.msg).join(', ');
      code = 'VALIDATION_ERROR';
    }
    if (typeof body?.code === 'string') code = body.code;
    if (body?.fields && typeof body.fields === 'object') fields = body.fields as Record<string, string>;
  } catch {
    /* non-JSON error body */
  }
  if (res.status === 403) code = code === `HTTP_403` ? 'FORBIDDEN' : code;
  if (res.status === 401) code = code === `HTTP_401` ? 'UNAUTHENTICATED' : code;
  return new ApiError(res.status, detail, code, fields);
}

/* -------------------------------------------------------------------------- */
/* Core request pipeline                                                      */
/* -------------------------------------------------------------------------- */

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  body?: unknown;
  formData?: FormData;
  query?: Record<string, string | number | boolean | undefined | null>;
  /** Extra request headers (e.g. `Idempotency-Key`); never used for auth. */
  headers?: Record<string, string>;
  auth?: boolean;
  signal?: AbortSignal;
  retryOnAuthError?: boolean;
}

function buildUrl(path: string, query?: RequestOptions['query']): string {
  const prefix = path.startsWith('/webhooks') || path === '/health' || path === '/ready' ? '' : API_PREFIX;
  const base = `${API_BASE}${prefix}${path}`;
  if (!query) return base;
  const params = new URLSearchParams();
  Object.entries(query).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') params.set(key, String(value));
  });
  const qs = params.toString();
  return qs ? `${base}?${qs}` : base;
}

let refreshInFlight: Promise<boolean> | null = null;

async function refreshSession(): Promise<boolean> {
  if (refreshInFlight) return refreshInFlight;
  const refreshToken = getRefreshToken();
  if (!refreshToken) return false;

  refreshInFlight = (async () => {
    try {
      const res = await fetch(buildUrl('/auth/refresh'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!res.ok) {
        clearSession();
        return false;
      }
      const session = (await res.json()) as AuthSession;
      storeSession(session);
      return true;
    } catch {
      clearSession();
      return false;
    } finally {
      refreshInFlight = null;
    }
  })();

  return refreshInFlight;
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, formData, query, headers: extraHeaders, auth = true, signal, retryOnAuthError = true } =
    options;
  const headers: Record<string, string> = { Accept: 'application/json', ...extraHeaders };

  if (auth) {
    const token = getAccessToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }

  let payload: BodyInit | undefined;
  if (formData) {
    payload = formData; // browser sets the multipart boundary
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  }

  const res = await fetch(buildUrl(path, query), {
    method,
    headers,
    body: payload,
    signal,
    cache: 'no-store',
  });

  if (res.status === 401 && auth && retryOnAuthError) {
    const refreshed = await refreshSession();
    if (refreshed) {
      return request<T>(path, { ...options, retryOnAuthError: false });
    }
  }

  if (!res.ok) throw await parseError(res);
  if (res.status === 204) return undefined as T;

  const contentType = res.headers.get('content-type') ?? '';
  if (!contentType.includes('application/json')) return (await res.text()) as unknown as T;
  return (await res.json()) as T;
}

/** Fetch a binary/file response (exports, PDFs) and return a Blob. */
export async function requestBlob(path: string, query?: RequestOptions['query']): Promise<Blob> {
  const token = getAccessToken();
  const res = await fetch(buildUrl(path, query), {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    cache: 'no-store',
  });
  if (res.status === 401 && (await refreshSession())) return requestBlob(path, query);
  if (!res.ok) throw await parseError(res);
  return res.blob();
}

/* -------------------------------------------------------------------------- */
/* Typed endpoint groups                                                      */
/* -------------------------------------------------------------------------- */

export interface RegisterPayload {
  org_name: string;
  gstin?: string;
  address?: string;
  full_name: string;
  email: string;
  password: string;
  currency?: string;
  approval_threshold_amount?: number;
}

export interface RfqCreatePayload {
  title: string;
  item_name: string;
  quantity: number;
  unit: string;
  specs?: string;
  target_budget?: number | null;
  deadline: string;
  vendor_ids: string[];
  channels?: 'EMAIL' | 'WHATSAPP' | 'BOTH';
  dispatch_now?: boolean;
}

export interface VoiceCampaignCreate {
  rfq_id: string;
  vendor_ids: string[];
  buyer_phone?: string | null;
  language?: 'en-IN' | 'hi-IN' | 'hinglish';
  max_vendors?: number;
  target_unit_price?: number | null;
  requirements?: Record<string, unknown>;
}

export interface VoiceNegotiationCreate {
  event_type:
    | 'PRICE_PROPOSED'
    | 'PRICE_AGREED'
    | 'QUANTITY_CHANGED'
    | 'DELIVERY_CHANGED'
    | 'PAYMENT_CHANGED'
    | 'WARRANTY_CHANGED'
    | 'OTHER_TERM_CHANGED';
  field_name: string;
  previous_value?: string | null;
  new_value?: string | null;
  proposed_by?: 'AI_AGENT' | 'VENDOR' | 'BUYER';
  accepted?: boolean | null;
  notes?: string | null;
}

export interface VendorPayload {
  company_name: string;
  contact_name?: string | null;
  email?: string | null;
  whatsapp_number?: string | null;
  gstin?: string | null;
  category?: string | null;
  city?: string | null;
  rating?: number;
  avg_delivery_days?: number;
  /** Voice procurement. Omit `phone` on update to keep the number already on file. */
  phone?: string | null;
  voice_consent?: boolean;
  min_order_quantity?: number | null;
  availability_status?: 'AVAILABLE' | 'BUSY' | 'UNAVAILABLE' | null;
}

export const api = {
  /* ---- auth ---- */
  register: (payload: RegisterPayload) =>
    request<AuthSession>('/auth/register', { method: 'POST', body: payload, auth: false }),
  login: (email: string, password: string) =>
    request<AuthSession>('/auth/login', { method: 'POST', body: { email, password }, auth: false }),
  logout: () => request<{ ok: boolean }>('/auth/logout', { method: 'POST' }),
  me: () => request<{ user: User; organization: Organization }>('/auth/me'),

  /* ---- org & team ---- */
  getOrg: () => request<Organization>('/org'),
  updateOrg: (payload: Partial<Pick<Organization, 'name' | 'gstin' | 'address' | 'approval_threshold_amount' | 'currency'>>) =>
    request<Organization>('/org', { method: 'PATCH', body: payload }),
  listUsers: () => request<ListEnvelope<User>>('/org/users'),
  inviteUser: (payload: { email: string; full_name: string; role: UserRole; password?: string }) =>
    request<User & { temporary_password?: string }>('/org/users', { method: 'POST', body: payload }),
  updateUser: (userId: string, payload: { full_name?: string; role?: UserRole; is_active?: boolean; password?: string }) =>
    request<User>(`/org/users/${userId}`, { method: 'PATCH', body: payload }),
  deactivateUser: (userId: string) => request<{ ok: boolean }>(`/org/users/${userId}`, { method: 'DELETE' }),

  /* ---- vendors ---- */
  listVendors: (query?: { search?: string; category?: string; include_archived?: boolean; limit?: number; offset?: number }) =>
    request<ListEnvelope<Vendor>>('/vendors', { query }),
  createVendor: (payload: VendorPayload) => request<Vendor>('/vendors', { method: 'POST', body: payload }),
  updateVendor: (id: string, payload: Partial<VendorPayload>) =>
    request<Vendor>(`/vendors/${id}`, { method: 'PATCH', body: payload }),
  archiveVendor: (id: string) => request<{ ok: boolean }>(`/vendors/${id}`, { method: 'DELETE' }),
  vendorCategories: () => request<{ items: string[] }>('/vendors/categories'),

  /* ---- rfqs ---- */
  listRfqs: (query?: { status?: RfqStatus; search?: string; vendor_id?: string; limit?: number; offset?: number }) =>
    request<ListEnvelope<Rfq>>('/rfqs', { query }),
  createRfq: (payload: RfqCreatePayload) => request<Rfq>('/rfqs', { method: 'POST', body: payload }),
  getRfq: (id: string) => request<RfqDetail>(`/rfqs/${id}`),
  updateRfq: (id: string, payload: Partial<RfqCreatePayload> & { status?: RfqStatus }) =>
    request<Rfq>(`/rfqs/${id}`, { method: 'PATCH', body: payload }),
  dispatchRfq: (id: string, payload?: { channels?: 'EMAIL' | 'WHATSAPP' | 'BOTH'; vendor_ids?: string[] }) =>
    request<{ rfq: Rfq; dispatched: Array<{ vendor_id: string; channel: string; status: string; reference: string | null; error: string | null }> }>(
      `/rfqs/${id}/dispatch`,
      { method: 'POST', body: payload ?? {} },
    ),
  cancelRfq: (id: string, reason?: string) =>
    request<Rfq>(`/rfqs/${id}/cancel`, { method: 'POST', body: { reason } }),
  comparison: (id: string) => request<Comparison>(`/rfqs/${id}/comparison`),
  exportRfq: (id: string, format: 'csv' | 'xlsx') => requestBlob(`/rfqs/${id}/export`, { format }),
  listNegotiations: (id: string) => request<ListEnvelope<NegotiationDraft>>(`/rfqs/${id}/negotiations`),
  draftNegotiations: (id: string, payload?: { tone?: Tone; top_n?: number; quote_ids?: string[] }) =>
    request<{ drafts: NegotiationDraft[] }>(`/rfqs/${id}/negotiations/draft`, { method: 'POST', body: payload ?? {} }),

  /* ---- quotes ---- */
  listQuotes: (rfqId: string) => request<ListEnvelope<Quote>>(`/rfqs/${rfqId}/quotes`),
  createQuote: (
    rfqId: string,
    payload: {
      vendor_id: string;
      unit_price: number;
      gst_percent: number;
      freight_cost: number;
      credit_days: number;
      delivery_days: number;
      validity_date?: string | null;
      raw_text?: string | null;
    },
  ) => request<Quote>(`/rfqs/${rfqId}/quotes`, { method: 'POST', body: payload }),
  uploadQuote: (rfqId: string, vendorId: string, file: File, note?: string) => {
    const fd = new FormData();
    fd.append('vendor_id', vendorId);
    fd.append('file', file);
    if (note) fd.append('note', note);
    return request<Quote>(`/rfqs/${rfqId}/quotes/upload`, { method: 'POST', formData: fd });
  },
  ingestTextQuote: (payload: { rfq_id: string; vendor_id: string; raw_text: string; source_channel?: string }) =>
    request<Quote>('/quotes/ingest-text', { method: 'POST', body: payload }),
  getQuote: (id: string) => request<Quote>(`/quotes/${id}`),
  setQuoteStatus: (id: string, status: 'SHORTLISTED' | 'REJECTED' | 'SELECTED') =>
    request<Quote>(`/quotes/${id}/status`, { method: 'PATCH', body: { status } }),
  quoteFileUrl: (id: string) => request<{ download_url: string; expires_in: number; storage_backend: string }>(`/quotes/${id}/file`),

  /* ---- negotiations ---- */
  updateNegotiation: (id: string, payload: { subject?: string; message_body?: string; tone?: Tone; channel?: 'EMAIL' | 'WHATSAPP' }) =>
    request<NegotiationDraft>(`/negotiations/${id}`, { method: 'PATCH', body: payload }),
  sendNegotiation: (id: string) =>
    request<NegotiationDraft>(`/negotiations/${id}/send`, { method: 'POST', body: {} }),

  /* ---- purchase orders ---- */
  listPurchaseOrders: (query?: { status?: string; search?: string; limit?: number; offset?: number }) =>
    request<ListEnvelope<PurchaseOrder>>('/purchase-orders', { query }),
  createPurchaseOrder: (payload: { rfq_id: string; quote_id: string; notes?: string }) =>
    request<PurchaseOrder>('/purchase-orders', { method: 'POST', body: payload }),
  getPurchaseOrder: (id: string) => request<PurchaseOrderDetail>(`/purchase-orders/${id}`),
  approvePurchaseOrder: (id: string) =>
    request<PurchaseOrder>(`/purchase-orders/${id}/approve`, { method: 'POST', body: { confirm: true } }),
  cancelPurchaseOrder: (id: string, reason?: string) =>
    request<PurchaseOrder>(`/purchase-orders/${id}/cancel`, { method: 'POST', body: { reason } }),
  purchaseOrderPdfUrl: (id: string) =>
    request<{ download_url: string; expires_in: number; storage_backend: string; filename: string }>(
      `/purchase-orders/${id}/pdf`,
    ),
  purchaseOrderPdfBlob: (id: string) => requestBlob(`/purchase-orders/${id}/download`),
  exportPurchaseOrders: (format: 'csv' | 'xlsx') => requestBlob('/purchase-orders/export', { format }),

  /* ---- dashboard & audit ---- */
  dashboard: () => request<DashboardSummary>('/dashboard/summary'),
  auditLogs: (query?: { entity_type?: string; entity_id?: string; action?: string; limit?: number; offset?: number }) =>
    request<ListEnvelope<AuditLog>>('/audit-logs', { query }),

  /* ---- dev simulator (404 in production) ---- */
  sampleQuotes: () => request<{ items: Array<{ label: string; channel: string; text: string; attachment_hint: string }> }>('/dev/sample-quotes'),
  simulateVendorReply: (payload: { rfq_id: string; vendor_id?: string; channel?: 'EMAIL' | 'WHATSAPP'; tone?: 'easy' | 'messy'; text?: string; attach_pdf?: boolean }) =>
    request<{ quote: Quote; rfq_status: string; comparison_delta: Record<string, unknown> }>('/dev/simulate-vendor-reply', {
      method: 'POST',
      body: payload,
    }),

  /* ---- meta ---- */
  meta: () => request<ApiMeta>('/meta', { auth: false }),

  /* ---- AI voice procurement ---- */
  voice: {
    config: () => request<VoiceConfig>('/voice-procurement/config'),
    dashboard: () => request<VoiceDashboard>('/voice-procurement/dashboard'),
    discoverVendors: (rfqId: string, query?: { category?: string; city?: string }) =>
      request<DiscoveryResponse>(`/voice-procurement/rfqs/${rfqId}/vendors`, { query }),
    createCampaign: (payload: VoiceCampaignCreate, idempotencyKey: string) =>
      request<VoiceCampaign>('/voice-procurement/campaigns', {
        method: 'POST',
        body: payload,
        headers: { 'Idempotency-Key': idempotencyKey },
      }),
    listCampaigns: (query?: { status?: string; limit?: number; offset?: number }) =>
      request<ListEnvelope<VoiceCampaign>>('/voice-procurement/campaigns', { query }),
    getCampaign: (id: string) => request<VoiceCampaignDetail>(`/voice-procurement/campaigns/${id}`),
    campaignVendors: (id: string) =>
      request<{ items: DiscoveredVendor[]; total: number }>(`/voice-procurement/campaigns/${id}/vendors`),
    startCampaign: (id: string, confirm: boolean) =>
      request<VoiceCampaign>(`/voice-procurement/campaigns/${id}/start`, { method: 'POST', body: { confirm } }),
    pauseCampaign: (id: string) =>
      request<VoiceCampaign>(`/voice-procurement/campaigns/${id}/pause`, { method: 'POST', body: {} }),
    resumeCampaign: (id: string) =>
      request<VoiceCampaign>(`/voice-procurement/campaigns/${id}/resume`, { method: 'POST', body: {} }),
    cancelCampaign: (id: string, reason?: string) =>
      request<VoiceCampaign>(`/voice-procurement/campaigns/${id}/cancel`, { method: 'POST', body: { reason } }),
    listCalls: (query?: { status?: string; campaign_id?: string; rfq_id?: string; limit?: number; offset?: number }) =>
      request<ListEnvelope<VoiceCall>>('/voice-procurement/calls', { query }),
    getCall: (id: string) => request<VoiceCall>(`/voice-procurement/calls/${id}`),
    transcript: (id: string) =>
      request<{ items: TranscriptLine[]; total: number }>(`/voice-procurement/calls/${id}/transcript`),
    quotation: (id: string) =>
      request<{ quotation: VoiceQuotation | null; not_provided?: string[] }>(`/voice-procurement/calls/${id}/quotation`),
    pauseCall: (id: string) =>
      request<VoiceCall>(`/voice-procurement/calls/${id}/pause`, { method: 'POST', body: {} }),
    resumeCall: (id: string) =>
      request<VoiceCall>(`/voice-procurement/calls/${id}/resume`, { method: 'POST', body: {} }),
    buyerDecision: (id: string, decision: 'APPROVED' | 'DECLINED' | 'CALL_LATER', notes?: string) =>
      request<VoiceCall>(`/voice-procurement/calls/${id}/buyer-approval`, {
        method: 'POST',
        body: { decision, notes },
      }),
    recordNegotiation: (id: string, payload: VoiceNegotiationCreate) =>
      request<ManualNegotiationResult>(`/voice-procurement/calls/${id}/negotiations`, { method: 'POST', body: payload }),
    retryCall: (id: string) =>
      request<VoiceCall>(`/voice-procurement/calls/${id}/retry`, { method: 'POST', body: {} }),
    simulateCall: (id: string, payload: { vendor_script?: string[]; buyer_reply?: string }) =>
      request<VoiceCall>(`/voice-procurement/calls/${id}/simulate`, { method: 'POST', body: payload }),
    endConference: (id: string) =>
      request<{ ok: boolean; status: string; end_reason: string | null }>(`/voice-procurement/conferences/${id}/end`, {
        method: 'POST',
        body: {},
      }),
    setConferenceAi: (id: string, payload: { enabled?: boolean; muted?: boolean }) =>
      request<{ ai_enabled: boolean; ai_muted: boolean }>(`/voice-procurement/conferences/${id}/ai`, {
        method: 'POST',
        body: payload,
      }),
    speakInConference: (id: string, text: string) =>
      request<{ ok?: boolean; text?: string }>(`/voice-procurement/conferences/${id}/speak`, {
        method: 'POST',
        body: { text },
      }),
    rfqQuotations: (rfqId: string) =>
      request<{ items: VoiceQuotation[]; total: number }>(`/voice-procurement/rfqs/${rfqId}/quotations`),
    rfqComparison: (rfqId: string, weights?: Partial<Record<ComparisonCriterionKey, number>>) =>
      request<VoiceComparison>(`/voice-procurement/rfqs/${rfqId}/comparison`, { query: weights }),
    rfqSummary: (rfqId: string) => request<VoiceRfqSummary>(`/voice-procurement/rfqs/${rfqId}/summary`),
    verifyQuotation: (quotationId: string, fields: Record<string, string>) =>
      request<VoiceQuotation>(`/voice-procurement/quotations/${quotationId}/verify`, {
        method: 'POST',
        body: { fields },
      }),
    requestPhoneVerification: (phone: string) =>
      request<PhoneVerificationRequest>('/voice-procurement/buyer-phone/request-verification', {
        method: 'POST',
        body: { phone },
      }),
    verifyPhone: (code: string) =>
      request<PhoneVerificationResult>('/voice-procurement/buyer-phone/verify', { method: 'POST', body: { code } }),
    purgeExpired: () =>
      request<{ ok: boolean } & Record<string, number>>('/voice-procurement/admin/purge', { method: 'POST', body: {} }),
  },

  /* ---- health ---- */
  health: () => request<{ status: string; app: string; version: string; env: string }>('/health', { auth: false }),
};
