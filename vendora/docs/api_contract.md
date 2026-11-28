# Vendora API Contract (v1) — LOCKED SHARED CONTRACT

> Owner: Main Orchestrator. **Sub-agents MUST NOT change this file.** If an
> interface must change, stop and report the mismatch instead of editing.
>
> Base URL (dev): `http://localhost:8000` · Prefix: `/api/v1`
> Content type: `application/json` unless marked `multipart/form-data`.
> FastAPI app title: **Vendora API** · OpenAPI: `/docs`, `/openapi.json`.

---

## 0. Conventions every module must honour

### 0.1 Auth
* Access tokens: JWT HS256, 30 min TTL, claims `sub` (user id), `org_id`, `role`,
  `type` (`access`|`refresh`), `jti`, `iss=vendora`, `aud=vendora-api`.
* Transport: `Authorization: Bearer <access_token>` **or** HttpOnly cookie
  `vendora_access_token` (same name as `ACCESS_COOKIE_NAME` constant).
* Refresh token: 7 days, sent in body `{"refresh_token": "..."}` to `/auth/refresh`.
* `GET /api/v1/auth/me` is the canonical session probe for the frontend.

### 0.2 Tenant isolation (non-negotiable)
* Every business row carries `org_id`; every query filters on
  `current_user.org_id`. Never accept `org_id` from a request body or query.
* Cross-tenant access returns **404** (never 403 — do not leak existence).

### 0.3 RBAC matrix

| Capability | ADMIN | BUYER | APPROVER |
| :-- | :-: | :-: | :-: |
| Read dashboard, RFQs, vendors, quotes, POs, audit | ✅ | ✅ | ✅ |
| Create/update vendors | ✅ | ✅ | ❌ |
| Create/update/cancel RFQs, dispatch | ✅ | ✅ | ❌ |
| Upload/parse quotes, create negotiation drafts | ✅ | ✅ | ❌ |
| Send counter-offer | ✅ | ✅ | ❌ |
| Approve PO ≤ `org.approval_threshold_amount` | ✅ | ❌ | ✅ |
| Approve PO > `org.approval_threshold_amount` | ✅ | ❌ | ✅ |
| Manage org users & settings | ✅ | ❌ | ❌ |
| Export CSV/XLSX | ✅ | ✅ | ✅ |

Approval rule: `BUYER` may never approve a PO (any amount). `APPROVER` and
`ADMIN` may approve; if `total_amount > org.approval_threshold_amount` the
response must still succeed for APPROVER/ADMIN but the audit log records
`metadata.threshold_escalation = true`.

### 0.4 Error envelope
Every non-2xx response:

```json
{ "detail": "Human readable message", "code": "MACHINE_CODE", "fields": null }
```
`fields` is `{"field_name": "message"}` for `422` validation failures.
Status codes: `400 BAD_REQUEST`, `401 UNAUTHENTICATED`, `403 FORBIDDEN`,
`404 NOT_FOUND`, `409 CONFLICT`, `413 PAYLOAD_TOO_LARGE`, `415 UNSUPPORTED_MEDIA_TYPE`,
`422 VALIDATION_ERROR`, `429 RATE_LIMITED`, `500 INTERNAL_ERROR`.

### 0.5 Money & numbers
* DB: `Numeric(14,2)` / `Numeric(16,2)`; computed server-side with `Decimal`.
* JSON: monetary & percent fields are **numbers** rounded to 2 dp (e.g. `145000.0`,
  `18.0`). Ratios (`confidence_score`) are `0.0–1.0` numbers with 3 dp.
* Formatting (₹, lakh separators) is a frontend concern only.

### 0.6 List envelope
All list endpoints return:

```json
{ "items": [ ... ], "total": 42, "limit": 50, "offset": 0 }
```
Query params: `limit` (1–200, default 50), `offset` (≥0, default 0), plus
endpoint-specific filters.

### 0.7 Enumerations (string values, uppercase)
`UserRole`: `ADMIN|BUYER|APPROVER` ·
`RfqStatus`: `DRAFT|DISPATCHED|COLLECTING_QUOTES|UNDER_REVIEW|NEGOTIATING|APPROVED|PO_ISSUED|CLOSED|CANCELLED` ·
`QuoteStatus`: `RECEIVED|PARSED|PARSING_FAILED|SHORTLISTED|REJECTED|SELECTED` ·
`NegotiationStatus`: `DRAFTED|SENT|ACCEPTED|DECLINED|CANCELLED` ·
`PoStatus`: `PENDING_APPROVAL|APPROVED|ISSUED|CANCELLED` ·
`DispatchChannel`: `EMAIL|WHATSAPP|BOTH|MANUAL` ·
`DispatchStatus`: `PENDING|SENT|FAILED|RECEIVED` ·
`Tone`: `ENGLISH|HINGLISH`.

### 0.8 Auth dependencies (backend)
`app.auth.dependencies`: `get_current_user`, `get_current_org`, `require_roles([...])`,
plus aliases `CurrentUser`, `CurrentOrg`, `DbSession`, `AdminUser`, `BuyerUser`,
`ApproverUser`.

---

## 1. Schemas (Pydantic v2 field names — canonical)

```ts
Organization { id: uuid, name: str, gstin: str|null, address: str|null,
               approval_threshold_amount: number, currency: str, created_at: iso }

User { id: uuid, org_id: uuid, email: str, full_name: str,
       role: "ADMIN"|"BUYER"|"APPROVER", is_active: bool,
       last_login_at: iso|null, created_at: iso }

AuthSession { access_token: str, refresh_token: str, token_type: "bearer",
              expires_in: int, user: User, organization: Organization }

Vendor { id: uuid, org_id: uuid, company_name: str, contact_name: str|null,
         email: str|null, whatsapp_number: str|null, gstin: str|null,
         category: str|null, city: str|null, rating: number /*0-5, 1dp*/,
         avg_delivery_days: int, is_archived: bool, created_at: iso }

Rfq { id: uuid, org_id: uuid, created_by: uuid, created_by_name: str,
      rfq_code: str /*VND-RFQ-YYYY-NNNN*/, title: str, item_name: str,
      quantity: number, unit: str, specs: str|null, target_budget: number|null,
      deadline: date /*YYYY-MM-DD*/, status: RfqStatus, dispatched_at: iso|null,
      created_at: iso, vendor_count: int, quote_count: int,
      lowest_landed_cost: number|null, target_currency: str }

RfqVendor { id: uuid, vendor_id: uuid, vendor_name: str, vendor_email: str|null,
            vendor_whatsapp: str|null, dispatch_channel: DispatchChannel,
            dispatch_status: DispatchStatus, dispatched_at: iso|null,
            last_error: str|null }

Anomaly { code: str, severity: "danger"|"warning"|"info", message: str }
   codes: MISSING_GST | HIGH_FREIGHT | DELIVERY_PAST_DEADLINE | OVER_TARGET_BUDGET
          | LEAD_TIME_TIGHT | LOW_CONFIDENCE | MISSING_FIELD | UNIT_MISMATCH

Quote { id: uuid, org_id: uuid, rfq_id: uuid, vendor_id: uuid,
        vendor_name: str, vendor_rating: number|null,
        unit_price: number, gst_percent: number, freight_cost: number,
        subtotal: number, gst_amount: number, total_landed_cost: number,
        credit_days: int, delivery_days: int, validity_date: date|null,
        ai_score: number, confidence_score: number,
        anomalies: Anomaly[], raw_text: str|null, raw_file_key: str|null,
        raw_file_name: str|null, has_file: bool,
        status: QuoteStatus, source_channel: DispatchChannel, created_at: iso }

ComparisonRow { quote_id: uuid, vendor_id: uuid, vendor_name: str,
                vendor_rating: number, unit_price: number, quantity: number,
                freight_cost: number, gst_percent: number, gst_amount: number,
                total_landed_cost: number, credit_days: int, delivery_days: int,
                validity_date: date|null, ai_score: number, confidence_score: number,
                anomalies: Anomaly[], rank: int, is_lowest_landed_cost: bool,
                is_best_score: bool, savings_vs_highest: number,
                scores: { cost: number, delivery: number, rating: number, credit: number } }

Comparison { rfq: Rfq, rows: ComparisonRow[], lowest_landed_cost: number|null,
             highest_landed_cost: number|null, potential_savings: number,
             savings_percent: number, target_budget: number|null,
             weights: { landed_cost: 0.5, delivery: 0.25, rating: 0.15, credit: 0.10 } }

NegotiationDraft { id: uuid, org_id: uuid, rfq_id: uuid, quote_id: uuid,
                   vendor_id: uuid, vendor_name: str, channel: DispatchChannel,
                   tone: "ENGLISH"|"HINGLISH", subject: str, message_body: str,
                   target_price: number|null, status: NegotiationStatus,
                   sent_at: iso|null, created_at: iso }

PurchaseOrder { id: uuid, org_id: uuid, po_number: str /*VND-PO-YYYY-NNNN*/,
                rfq_id: uuid, rfq_code: str, rfq_title: str,
                winning_quote_id: uuid, vendor_id: uuid, vendor_name: str,
                total_amount: number, status: PoStatus,
                pdf_storage_key: str|null, has_pdf: bool,
                approved_by: uuid|null, approved_by_name: str|null,
                approved_at: iso|null, created_at: iso }

AuditLog { id: uuid, org_id: uuid, user_id: uuid|null, user_name: str|null,
           action: str, entity_type: str, entity_id: str|null,
           metadata: object, ip_address: str|null, created_at: iso }

DashboardSummary {
  active_rfqs: int, quotes_received: int, pending_approvals: int,
  total_po_value: number, approved_po_count: int,
  avg_savings_percent: number, savings_amount: number,
  vendors_count: int, currency: str,
  avg_quote_confidence: number,
  status_breakdown: { [RfqStatus]: int },
  savings_series: [{ label: str, saved: number }],   // last 6 months
  recent_rfqs: Rfq[], pending_approval_items: [{ po_id, po_number, rfq_code,
                 vendor_name, total_amount, created_at, status }]
}
```

---

## 2. Endpoints

### 2.1 Health & meta (`api/health.py`)
| Method | Path | Auth | Response |
| :-- | :-- | :-- | :-- |
| GET | `/health` | none | `{status:"ok", app:"Vendora", version, env, mock_ai, mock_external, storage_backend, timestamp}` |
| GET | `/ready` | none | `{status:"ready", database:"ok"|"error", redis:"ok"|"disabled"|"error"}` → 503 when DB down |
| GET | `/api/v1/meta` | none | `{name:"Vendora", version, api_version, currency_default:"INR", features:{...}}` |

### 2.2 Auth (`api/auth.py`)
| Method | Path | Auth | Body → Response |
| :-- | :-- | :-- | :-- |
| POST | `/auth/register` | none | `RegisterRequest` → `AuthSession` (201). Creates Organization + first ADMIN. |
| POST | `/auth/login` | none | `{email, password}` → `AuthSession`. 401 on bad creds. |
| POST | `/auth/refresh` | refresh | `{refresh_token}` → `AuthSession` |
| POST | `/auth/logout` | user | `{}` → `{ok:true}`, clears cookie |
| GET | `/auth/me` | user | `{user: User, organization: Organization}` |

`RegisterRequest`: `org_name`(2–200), `gstin`?, `address`?, `full_name`(2–160),
`email`, `password`(min 8), `currency`="INR", `approval_threshold_amount`?
(default 200000). Email uniqueness is global → `409 EMAIL_TAKEN`.

### 2.3 Organization & users (`api/auth.py` or `api/org.py`, owned by Sub-Agent 1)
| Method | Path | Role | Notes |
| :-- | :-- | :-- | :-- |
| GET | `/org` | any | current Organization |
| PATCH | `/org` | ADMIN | `{name?, gstin?, address?, approval_threshold_amount?, currency?}` |
| GET | `/org/users` | any | list envelope of `User` |
| POST | `/org/users` | ADMIN | `{email, full_name, role, password?}` → 201 `User`; generates temp password if omitted → `temporary_password` in response |
| PATCH | `/org/users/{user_id}` | ADMIN | `{full_name?, role?, is_active?, password?}` |
| DELETE | `/org/users/{user_id}` | ADMIN | soft-deactivate → `{ok:true}`; cannot deactivate self or last ADMIN |

### 2.4 Audit (`api/audit.py`, Sub-Agent 1)
| GET | `/audit-logs?entity_type=&entity_id=&action=&limit=&offset=` | any | list envelope `AuditLog`, newest first |

### 2.5 Vendors (`api/vendors.py`, Sub-Agent 2)
| GET | `/vendors?search=&category=&include_archived=false` | any |
| POST | `/vendors` | ADMIN, BUYER → 201 |
| GET | `/vendors/{id}` | any |
| PATCH | `/vendors/{id}` | ADMIN, BUYER |
| DELETE | `/vendors/{id}` | ADMIN, BUYER → archive `{ok:true}` |
| GET | `/vendors/categories` | any → `{items: string[]}` |

`VendorCreate`: `company_name`, `contact_name?`, `email?`(EmailStr), `whatsapp_number?`
(`^\+?[1-9]\d{7,14}$`), `gstin?` (15 chars when present), `category?`, `city?`,
`rating?`(0–5), `avg_delivery_days?`(1–180).

### 2.6 RFQs (`api/rfqs.py`, Sub-Agent 2)
| POST | `/rfqs` | ADMIN, BUYER | `RfqCreate` → 201 `Rfq`; `dispatch_now=true` triggers dispatch |
| GET | `/rfqs?status=&search=&vendor_id=` | any |
| GET | `/rfqs/{id}` | any | `{rfq: Rfq, vendors: RfqVendor[], quotes: Quote[]}` |
| PATCH | `/rfqs/{id}` | ADMIN, BUYER | editable while not PO_ISSUED/CLOSED |
| POST | `/rfqs/{id}/dispatch` | ADMIN, BUYER | `{channels?: DispatchChannel, vendor_ids?: uuid[]}` → `{rfq, dispatched: [{vendor_id, channel, status, reference, error}]}` |
| POST | `/rfqs/{id}/cancel` | ADMIN, BUYER | `{reason?}` |
| GET | `/rfqs/{id}/comparison` | any | `Comparison` |
| GET | `/rfqs/{id}/export?format=csv|xlsx` | any | file stream, `Content-Disposition: attachment` |
| GET | `/rfqs/{id}/negotiations` | any | list envelope `NegotiationDraft` |
| POST | `/rfqs/{id}/negotiations/draft` | ADMIN, BUYER | `{tone?, top_n?=3, quote_ids?}` → `{drafts: NegotiationDraft[]}` (creates + persists DRAFTED) |

`RfqCreate`: `title`, `item_name`, `quantity`(>0), `unit`, `specs?`,
`target_budget?`(≥0), `deadline`(date, ≥ today), `vendor_ids`(1–10, all in org),
`channels`(`EMAIL|WHATSAPP|BOTH`, default `BOTH`), `dispatch_now`(default true).
`rfq_code` generated as `VND-RFQ-{year}-{0000 sequence per org}`.

### 2.7 Quotes (`api/quotes.py`, Sub-Agent 2; parsing via `app.ai`)
| GET | `/rfqs/{id}/quotes` | any | list envelope `Quote` |
| POST | `/rfqs/{id}/quotes` | ADMIN, BUYER | `QuoteCreate` (manual structured entry) → 201 `Quote` |
| POST | `/rfqs/{id}/quotes/upload` | ADMIN, BUYER | multipart: `vendor_id`, `file`(PDF/XLSX/CSV/PNG/JPG ≤10MB), `note?` → 201 `Quote` (parsed by AI; on parse failure creates `Quote` with `status=PARSING_FAILED` and `detail` inside `metadata`) |
| POST | `/quotes/ingest-text` | ADMIN, BUYER | `{rfq_id, vendor_id, raw_text, source_channel}` → `Quote` (WhatsApp/email paste path) |
| GET | `/quotes/{id}` | any | `Quote` |
| PATCH | `/quotes/{id}/status` | ADMIN, BUYER | `{status: SHORTLISTED|REJECTED|SELECTED}` |
| GET | `/quotes/{id}/file` | any | `{download_url: str, expires_in: int, storage_backend: str}` |

`QuoteCreate`: `vendor_id`, `unit_price`(>0), `gst_percent`(0–28),
`freight_cost`(≥0), `credit_days`(0–365), `delivery_days`(1–365),
`validity_date?`, `raw_text?`. `total_landed_cost` is always server-computed.

### 2.8 Negotiations (`api/quotes.py` or `api/rfqs.py`, Sub-Agent 2 route + Sub-Agent 3 engine)
| PATCH | `/negotiations/{id}` | ADMIN, BUYER | `{subject?, message_body?, tone?, channel?}` |
| POST | `/negotiations/{id}/send` | ADMIN, BUYER | **explicit human confirmation** → dispatches via email/WhatsApp, sets `SENT` + audit `NEGOTIATION_SENT` |

### 2.9 Purchase orders (`api/purchase_orders.py`, Sub-Agent 2; PDF via `app.pdf`)
| POST | `/purchase-orders` | ADMIN, BUYER | `{rfq_id, quote_id, notes?}` → 201 `PurchaseOrder`. Creating a PO ≠ issuing: `status=PENDING_APPROVAL`. BUYER cannot approve → must be approved by APPROVER/ADMIN via `/approve`. |
| GET | `/purchase-orders?status=&search=` | any |
| GET | `/purchase-orders/{id}` | any | `{po: PurchaseOrder, quote: Quote, vendor: Vendor, rfq: Rfq}` |
| POST | `/purchase-orders/{id}/approve` | APPROVER, ADMIN | `{confirm: true}` required → generates PDF, uploads, `status=ISSUED`, audit `PO_APPROVED`. `403` for BUYER. |
| GET | `/purchase-orders/{id}/pdf` | any | `{download_url, expires_in, storage_backend, filename}` |
| GET | `/purchase-orders/{id}/download` | any | 302/stream to PDF |
| POST | `/purchase-orders/{id}/cancel` | ADMIN, APPROVER | `{reason?}` |
| GET | `/purchase-orders/export?format=csv|xlsx` | any | file stream |

PDF/PO numbers: `VND-PO-{year}-{0000 sequence per org}`.

### 2.10 Dashboard (`api/dashboard.py`, Sub-Agent 2)
| GET | `/dashboard/summary` | any | `DashboardSummary` |

### 2.11 Dev simulator (`api/dev_simulator.py`, Sub-Agent 6) — 404 when `ENV=production`
| GET | `/dev/sample-quotes` | dev | `{items: [{label, channel, text, attachment_hint}]}` |
| POST | `/dev/simulate-vendor-reply` | dev | `{rfq_id, vendor_id?, channel?("EMAIL"|"WHATSAPP"), tone?("easy"|"messy"), text?, attach_pdf?(bool)}` → `{quote: Quote, rfq_status, comparison_delta: {...}}` |
| POST | `/dev/reset-demo` | dev | reseeds the demo tenant → `{ok, org_id}` |

### 2.12 Webhooks (`integrations/webhook_router.py`, Sub-Agent 4) — mounted at root, not under `/api/v1`
| GET | `/webhooks/whatsapp` | none | Meta verification: `hub.mode`, `hub.verify_token`, `hub.challenge` |
| POST | `/webhooks/whatsapp` | HMAC | Header `X-Hub-Signature-256: sha256=<hex hmac of raw body with WHATSAPP_WEBHOOK_SECRET>`; `MOCK_EXTERNAL=true` skips verification |
| POST | `/webhooks/email` | HMAC | Header `X-Vendora-Signature: sha256=<hex hmac of raw body with INBOUND_EMAIL_SECRET>` |
| POST | `/webhooks/inbound-email` (alias) | HMAC | same as above |

Inbound payloads (canonical, normalised):

```json
// email
{ "from": "sales@vendor.example", "subject": "Re: VND-RFQ-2026-0042",
  "text": "Unit price 72.5 ...", "attachments": [{"filename":"quote.pdf","mime_type":"application/pdf","content_base64":"..."}] }
// whatsapp (also accepts the native Meta Cloud API shape)
{ "from": "+919820011001", "text": "72.50 per kg, 18% GST, freight 1800, 15 days credit", "rfq_code": "VND-RFQ-2026-0042", "attachments": [] }
```
Matching order: `rfq_code` in subject/body/hour first → vendor by `from` email or
WhatsApp number (normalised digits) within the org. Unmatched → `202 {matched:false,
reason}` and no data is written.

Webhook response: `{ok: true, matched: true, rfq_code, vendor_id, quote_id,
parse_status, anomalies_count, message}`.

---

## 3. Internal module interfaces (import paths sub-agents must expose)

```python
# app.services.costing  (LOCKED - orchestrator owns; pure functions)
compute_landed_cost(*, unit_price, quantity, freight_cost=0, gst_percent=18) -> Decimal
landed_cost_breakdown(...) -> LandedCostBreakdown(subtotal, freight_cost,
     taxable_amount, gst_percent, gst_amount, total_landed_cost)
score_candidates(candidates: list[ScoreCandidate], *, deadline, today) -> list[ScoreResult]
   # ScoreCandidate(quote_id, vendor_name, total_landed_cost, delivery_days,
   #                credit_days, vendor_rating)
   # ScoreResult(quote_id, vendor_name, ai_score, cost_score, delivery_score,
   #             rating_score, credit_score, is_lowest_cost, rank)

# app.services.audit_service  (Sub-Agent 1)
async def log_audit(db, *, org_id, user_id, action: AuditAction|str, entity_type: str,
                    entity_id: str|None = None, metadata: dict|None = None,
                    ip_address: str|None = None) -> AuditLog
async def list_audit_logs(db, *, org_id, ...) -> tuple[list[AuditLog], int]

# app.storage.storage_service  (Sub-Agent 4)
class StorageError(Exception)
validate_upload(filename: str, content: bytes, declared_mime: str|None) -> tuple[str, str]  # (sanitized_name, mime)
async def upload_file(*, org_id, key_prefix: str, filename: str, content: bytes,
                      content_type: str|None = None) -> str   # returns storage key
async def read_file(storage_key: str) -> bytes
async def get_download_url(storage_key: str, *, filename: str|None = None,
                           expires_in: int|None = None) -> str
def build_key(*, org_id, prefix: str, filename: str) -> str
ALLOWED_MIME_TYPES, MAX_UPLOAD_BYTES

# app.ai  (Sub-Agent 3)
# app.ai.quote_parser
@dataclass ParsedQuote: unit_price: Decimal|None, gst_percent: Decimal|None,
    freight_cost: Decimal|None, credit_days: int|None, delivery_days: int|None,
    validity_date: date|None, item_name: str|None, quantity: Decimal|None,
    unit: str|None, confidence_score: Decimal, anomalies: list[dict],
    raw_text: str, model: str, used_mock: bool
async def parse_quote(*, raw_text: str|None = None, file_bytes: bytes|None = None,
    filename: str|None = None, content_type: str|None = None, rfq, vendor) -> ParsedQuote
def evaluate_anomalies(*, parsed: dict, rfq, gst_expected: Decimal = 18) -> list[dict]
# app.ai.negotiation_agent
@dataclass NegotiationMessage: subject: str, body: str, tone: str, target_price: Decimal|None
async def draft_counter_offer(*, rfq, quote, vendor, tone: Tone = Tone.ENGLISH,
    benchmark_landed_cost: Decimal|None = None, rank: int = 1) -> NegotiationMessage
def fallback_counter_offer(...) -> NegotiationMessage

# app.pdf.po_generator  (Sub-Agent 4)
async def generate_po_pdf(*, po, rfq, quote, vendor, organization, approver_name: str|None,
    output_dir: Path|None = None) -> tuple[bytes, str]   # (pdf bytes, filename)

# app.integrations.email_client / whatsapp_client  (Sub-Agent 4)
@dataclass SendResult: ok: bool, provider: str, reference: str|None, error: str|None, mock: bool
async def send_email(*, to: str, subject: str, body_text: str, body_html: str|None = None,
    attachments: list[tuple[str, bytes, str]]|None = None) -> SendResult
async def send_whatsapp(*, to: str, body_text: str) -> SendResult
def normalise_phone(number: str) -> str

# app.services.orchestration_service  (Sub-Agent 6)
async def dispatch_rfq(db, *, rfq, rfq_vendors, organization, channels, actor) -> list[dict]
async def ingest_quote(db, *, rfq, vendor, organization, raw_text=None, file_bytes=None,
    filename=None, content_type=None, source_channel=DispatchChannel.EMAIL,
    uploaded_by=None) -> Quote
async def generate_negotiation_drafts(db, *, rfq, organization, actor, tone=Tone.ENGLISH,
    top_n=3, quote_ids=None) -> list[NegotiationDraft]
async def send_negotiation(db, *, draft, organization, actor) -> NegotiationDraft
async def create_purchase_order(db, *, rfq, quote, actor) -> PurchaseOrder
async def approve_purchase_order(db, *, po, actor, organization) -> PurchaseOrder
async def build_comparison(db, *, rfq, quotes) -> dict
```

`app.services.rfq_service` must expose `compute_landed_cost` re-exported from
`app.services.costing` for backwards compatibility, plus `next_rfq_code(db, org_id)`
and `next_po_number(db, org_id)`.

---

## 4. Frontend contract notes (Sub-Agent 5/7)
* `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`) + `/api/v1`.
* Tokens in `localStorage` keys `vendora.access_token` / `vendora.refresh_token`;
  attach `Authorization: Bearer`; on `401` call `/auth/refresh` once then retry.
* Numeric JSON fields arrive as numbers; format with `Intl.NumberFormat('en-IN')`.
* Dates: `created_at` ISO-8601 UTC; `deadline`/`validity_date` plain `YYYY-MM-DD`.
* Always render `code`/`detail` from the error envelope; never show raw stacks.
