/**
 * Vendora API client — the single HTTP boundary for the whole frontend.
 *
 * Rules (see docs/api_contract.md §4):
 *  - Tokens live in HttpOnly cookies set by the backend (`vendora_access_token`
 *    / `vendora_refresh_token`) — never in localStorage, so an XSS payload
 *    cannot steal them. The browser attaches them automatically.
 *  - Every request is sent same-origin with `credentials: 'same-origin'`.
 *  - A single 401 triggers one refresh + replay; a second 401 clears the session.
 *  - Only non-sensitive display data (user / org profile) is cached in
 *    localStorage for instant hydration; it is re-verified against /auth/me.
 *  - Errors are normalised to `ApiError` (code/detail/fields) for UI rendering.
 *  - All URLs are relative (`/api/v1/...`). `next.config.mjs` rewrites `/api/*`
 *    to the FastAPI backend, so the browser never needs to know the backend host.
 */

import type {
  AuditLog,
  AuthSession,
  CallDetail,
  CallProviderStatus,
  CallSession,
  CallStatus,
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
  VendorComparison,
} from '@/types/api';

export const SESSION_USER_KEY = 'vendora.user';
export const SESSION_ORG_KEY = 'vendora.org';

const RAW_API_BASE = (process.env.NEXT_PUBLIC_API_URL ?? '').replace(/\/$/, '');
const API_BASE = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(RAW_API_BASE) ? '' : RAW_API_BASE;
const API_PREFIX = '/api/v1';

/** Direct backend base (only used when NEXT_PUBLIC_API_URL points at a non-localhost host). */
export function backendBase(): string {
  return API_BASE;
}

/* -------------------------------------------------------------------------- */
/* Session display cache (non-sensitive)                                      */
/* -------------------------------------------------------------------------- */

/**
 * Auth tokens are intentionally NOT stored here — the backend issues them as
 * HttpOnly cookies, which the browser attaches automatically. Only the
 * user/org profile is cached for instant hydration, and it is re-verified
 * against `/auth/me` on every session check.
 */

export function storeSession(session: AuthSession): void {
  if (typeof window === 'undefined') return;
  window.localStorage.setItem(SESSION_USER_KEY, JSON.stringify(session.user));
  window.localStorage.setItem(SESSION_ORG_KEY, JSON.stringify(session.organization));
  window.dispatchEvent(new Event('vendora:session'));
}

export function clearSession(): void {
  if (typeof window === 'undefined') return;
  [SESSION_USER_KEY, SESSION_ORG_KEY].forEach((k) => window.localStorage.removeItem(k));
  window.dispatchEvent(new Event('vendora:session'));
}

export function cachedUser(): User | null {
  if (typeof window === 'undefined') return null;
  const raw = window.localStorage.getItem(SESSION_USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as User;
  } catch {
    return null;
  }
}

export function cachedOrg(): Organization | null {
  if (typeof window === 'undefined') return null;
  const raw = window.localStorage.getItem(SESSION_ORG_KEY);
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

  refreshInFlight = (async () => {
    try {
      // The refresh token rides in the HttpOnly `vendora_refresh_token`
      // cookie; the request body stays empty.
      const res = await fetch(buildUrl('/auth/refresh'), {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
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
  const { method = 'GET', body, formData, query, auth = true, signal, retryOnAuthError = true } = options;
  // `auth` is kept for API compatibility: the session cookie is attached
  // automatically by the browser for same-origin requests, so there is no
  // Authorization header to build.
  void auth;
  const headers: Record<string, string> = { Accept: 'application/json' };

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
    credentials: 'same-origin',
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
  const res = await fetch(buildUrl(path, query), {
    cache: 'no-store',
    credentials: 'same-origin',
  });
  if (res.status === 401 && (await refreshSession())) return requestBlob(path, query);
  if (!res.ok) throw await parseError(res);
  return res.blob();
}

/**
 * Stream an SSE endpoint (AI assistant chat). Calls `onDelta` for each token
 * chunk and resolves with the final metadata once the stream closes.
 */
export async function streamSse<T>(
  path: string,
  body: unknown,
  onDelta: (delta: string) => void,
  signal?: AbortSignal,
): Promise<T> {
  const res = await fetch(buildUrl(path), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(body),
    signal,
    cache: 'no-store',
  });
  if (!res.ok || !res.body) {
    throw await parseError(res);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let final: T = {} as T;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const events = buffer.split('\n\n');
    buffer = events.pop() ?? '';
    for (const event of events) {
      for (const line of event.split('\n')) {
        if (!line.startsWith('data: ')) continue;
        try {
          const payload = JSON.parse(line.slice(6)) as {
            delta?: string;
            done?: boolean;
            matched_vendors?: number;
            error?: string;
          };
          if (payload.delta) onDelta(payload.delta);
          if (payload.done) final = { ...final, ...payload } as T;
          if (payload.error) throw new ApiError(502, payload.error, 'ASSISTANT_ERROR');
        } catch (err) {
          if (err instanceof ApiError) throw err;
        }
      }
    }
  }
  return final;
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
  getVendor: (id: string) => request<Vendor>(`/vendors/${id}`),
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

  /* ---- AI assistant ---- */
  assistantCompare: (payload: { vendor_ids: string[]; context?: string | null }) =>
    request<{ ok: boolean; comparison: VendorComparison; vendor_count: number }>(
      '/assistant/compare',
      { method: 'POST', body: payload },
    ),

  /* ---- AI phone agent ---- */
  listCalls: (query?: { status?: CallStatus; limit?: number; offset?: number }) =>
    request<ListEnvelope<CallSession>>('/calls', { query }),
  callProvider: () => request<CallProviderStatus>('/calls/provider'),
  startCall: (payload: { vendor_id: string; context?: string | null }) =>
    request<CallSession>('/calls/start', { method: 'POST', body: payload }),
  getCall: (id: string) => request<CallDetail>(`/calls/${id}`),
  addTranscript: (id: string, payload: { speaker: 'AI' | 'VENDOR' | 'SYSTEM'; content: string }) =>
    request<{ ok: boolean; segment: { speaker: string; content: string }; status: CallStatus }>(
      `/calls/${id}/transcript`,
      { method: 'POST', body: payload },
    ),
  completeCall: (id: string) => request<CallSession>(`/calls/${id}/complete`, { method: 'POST', body: {} }),
  cancelCall: (id: string) => request<CallSession>(`/calls/${id}/cancel`, { method: 'POST', body: {} }),

  /* ---- meta ---- */
  meta: () => request<ApiMeta>('/meta', { auth: false }),

  /* ---- health ---- */
  health: () => request<{ status: string; app: string; version: string; env: string }>('/health', { auth: false }),
};
