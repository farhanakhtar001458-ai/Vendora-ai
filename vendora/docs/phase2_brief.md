# Phase 2 — Parallel Module Briefs (self-contained per sub-agent)

Every sub-agent is given `docs/SUBAGENT_BRIEF.md` (foundation + global rules) and
`docs/api_contract.md` (LOCKED contract), plus its own section below.

Shared environment facts:
* Repo root: `/home/user/Vendora-ai`; project root `/home/user/Vendora-ai/vendora`.
* Backend venv: `/home/user/Vendora-ai/vendora/.venv/bin/python` (Python 3.11
  interpreter, code targets 3.12 syntax — avoid 3.12-only runtime features).
* Dev database (already migrated + seeded):
  `DATABASE_URL=postgresql+asyncpg://postgres:@/vendora?host=/tmp/pgdata`
  (PostgreSQL 16.2). `vendora/.env` already points at it.
* No network. Do not add dependencies. `reportlab`, `openpyxl`, `pypdf`,
  `boto3`, `httpx`, `redis`, `python-jose`, `bcrypt`, `argon2-cffi` are installed.
* `app/main.py` is owned by the Main Orchestrator. Export a module-level
  `router = APIRouter(...)` (and any extra routers) from your API files.

---

## Sub-Agent 1 — Auth, RBAC, Audit, Observability

**Ownership (create/edit only these):**
`backend/app/api/auth.py`, `backend/app/api/org.py`, `backend/app/api/audit.py`,
`backend/app/api/health.py`, `backend/app/middleware/*`,
`backend/app/services/audit_service.py`, `backend/app/schemas/auth.py`,
`backend/app/schemas/org.py`, `backend/app/schemas/common.py`.

Do **not** touch: `app/main.py`, `app/models.py`, `app/db.py`, `app/config.py`,
`app/auth/security.py`, `app/auth/dependencies.py`, `app/schemas/__init__.py`
(Sub-Agent 2 owns it — import via `from app.schemas.common import ...`),
other agents' api modules.

Deliver:
1. `app/api/auth.py` — routers for `/auth` (register/login/refresh/logout/me) and
   `/org` + `/org/users` (per contract §2.2 / §2.3). Set the HttpOnly cookie
   `vendora_access_token` (name from `ACCESS_COOKIE_NAME`) **and** return tokens
   in the JSON body. `register` creates Org + first ADMIN atomically and audits
   `ORG_REGISTERED`. Login updates `last_login_at`, audits `USER_LOGIN`.
   Refresh rotates both tokens (verify `type == "refresh"`), rejects a token of
   the wrong type, and re-reads the user so a deactivated user cannot refresh.
   `logout` clears the cookie. `me` returns `{user, organization}`.
   `/org/users` list is tenant-scoped; invite generates a strong temporary
   password when not supplied (return it once as `temporary_password`), rejects
   duplicate emails globally with 409 `EMAIL_TAKEN`, validates role values.
   `DELETE /org/users/{id}` soft-deactivates and refuses to remove self or the
   last active ADMIN (409). Every mutation writes an audit log.
2. `app/services/audit_service.py` — `log_audit(...)` (never raises; logs and
   swallows DB errors so auditing cannot break a business transaction) and
   `list_audit_logs(...)` returning `(rows, total)` newest first, with filters
   `entity_type`, `entity_id`, `action`, `user_id`. `AuditLog` rows are
   append-only: no update/delete helpers.
3. `app/api/audit.py` — `GET /audit-logs` (contract §2.4), tenant-scoped,
   serialises `metadata` (model attr `metadata_json`) as `metadata` and joins
   `user_name`. Requires a member of any role.
4. `app/api/health.py` — `/health`, `/ready` (real DB `SELECT 1`, Redis ping with
   graceful "disabled" when unreachable), and `/api/v1/meta` (contract §2.1).
   `/ready` returns 503 with `database: "error"` when the DB check fails.
5. `app/middleware/` — (a) `RequestContextMiddleware`: structured JSON access log
   line per request `{ts, level, request_id, method, path, status, duration_ms,
   org_id, user_id, ip}` with an `X-Request-ID` response header; (b)
   `RateLimitMiddleware`: fixed-window per client IP using Redis
   (`INCR`+`EXPIRE`) with automatic in-memory fallback when Redis is unavailable,
   `settings.rate_limit_per_minute`, exempting `/health`, `/ready`, `/docs`,
   `/openapi.json`, and returning the standard error envelope with 429 and
   `Retry-After`. Both must be pure ASGI or `BaseHTTPMiddleware` subclasses
   importable as `from app.middleware.request_context import RequestContextMiddleware`
   and `from app.middleware.rate_limit import RateLimitMiddleware`, with a
   `build_cors_kwargs(settings)` helper for the orchestrator's `CORSMiddleware`
   config living in `app/middleware/security.py`.
6. `app/schemas/*.py` for auth/org/common: `ErrorEnvelope`, `RegisterRequest`,
   `LoginRequest`, `RefreshRequest`, `UserOut`, `OrgOut`, `AuthSession`,
   `UserInviteRequest`, `UserUpdateRequest`, `OrgUpdateRequest`,
   `ListEnvelope`, `AuditLogOut`. Use Pydantic v2 (`model_config =
   ConfigDict(from_attributes=True)`), strict lengths, `EmailStr`, and a password
   validator (≥8 chars, at least one letter and one digit).

Verification you must run and report:
* `cd vendora/backend && ../.venv/bin/python -c "from app.api import auth, org, audit, health; from app.middleware.rate_limit import RateLimitMiddleware; print('ok')"`
* a short asyncio script that registers a throwaway org/user, logs in, refreshes,
  calls `/org/users`, and asserts a second org cannot see the first org's users.
  (Use `httpx.ASGITransport` against a temporary FastAPI app that mounts only
  your routers — `app.main` does not exist yet.)

---

## Sub-Agent 2 — Core Procurement API, Landed Cost, Scoring, Exports

**Ownership (create/edit only these):**
`backend/app/schemas/__init__.py`, `backend/app/schemas/vendor.py`,
`backend/app/schemas/rfq.py`, `backend/app/schemas/quote.py`,
`backend/app/schemas/purchase_order.py`, `backend/app/schemas/dashboard.py`,
`backend/app/api/vendors.py`, `backend/app/api/rfqs.py`,
`backend/app/api/quotes.py`, `backend/app/api/purchase_orders.py`,
`backend/app/api/dashboard.py`, `backend/app/services/rfq_service.py`,
`backend/app/services/scoring_service.py`, `backend/app/services/quote_service.py`,
`backend/app/services/purchase_order_service.py`,
`backend/app/services/export_service.py`.

Do **not** touch `app/main.py`, `app/models.py`, `app/services/costing.py`,
`app/auth/*`, other agents' api modules, or any file under `app/ai`, `app/pdf`,
`app/storage`, `app/integrations`, `app/services/orchestration_service.py`,
`backend/tests/`.

Optional integrations (guard with lazy imports so missing modules never break
the import graph; **these modules will exist after Phase 2**):
`from app.services.orchestration_service import dispatch_rfq` (dispatch),
`from app.ai.quote_parser import parse_quote` (upload/ingest),
`from app.storage.storage_service import get_download_url` (file links),
`from app.pdf.po_generator import generate_po_pdf`, `from app.storage import storage_service`
(PO approval), `from app.integrations import email_client, whatsapp_client`
(negotiation send). Call them through `try/except ImportError` → return a clean
`503 SERVICE_UNAVAILABLE` envelope only for the affected endpoint, never crash
import-time. Sub-Agent 6 will replace these thin calls with the canonical
orchestration functions in Phase 3; keep the endpoint behaviour identical to the
contract so that swap is invisible.

Deliver every endpoint in contract §2.5–§2.10 except the AI parsing internals and
PDF generation internals (you call them; you don't implement them). Highlights:
* All schemas for vendors/RFQs/quotes/POs/dashboard/negotiations, per §2.7/§1
  field names exactly (`anomalies` (not `anomalies_json`), `has_file`,
  `vendor_name`, `created_by_name`, `lowest_landed_cost`, `quote_count`,
  `vendor_count`, `savings_vs_highest`, `scores.{cost,delivery,rating,credit}`).
  Provide `ErrorEnvelope`-compatible error raising via
  `HTTPException(status_code=..., detail=...)` plus a helper that attaches
  `code` (FastAPI cannot add `code` to `detail` — instead raise
  `HTTPException(status_code, detail={"detail": msg, "code": CODE})` **only if**
  the orchestrator's handler unwraps it; simplest correct approach: define
  `app.schemas.common.ApiError` and raise `HTTPException(detail=msg)` while
  adding the machine code through a custom exception class
  `class VendoraHTTPError(Exception)` + handler in `app/main.py` that the
  orchestrator will add; export `VendoraHTTPError` from
  `app/services/errors.py` (yours) with fields `status_code`, `code`, `detail`,
  `fields`).
* Landed cost & scoring must use `app.services.costing` only.
* `rfq_service.py`: `next_rfq_code(db, org_id)`, `next_po_number(db, org_id)`
  (per-org per-year sequence, race-safe via `SELECT ... FOR UPDATE`-free
  "max+1 in a transaction with unique constraint retry" loop),
  `compute_landed_cost` re-export, `rfq_to_out`, `quote_to_out` serialisers,
  and dispatch bookkeeping helpers.
* `scoring_service.py`: `recalculate_rfq_scores(db, rfq, quotes)` that calls
  `score_candidates` and persists `ai_score` on each quote; `build_comparison`
  assembling the `Comparison` payload with `savings_vs_highest`, rank,
  `is_lowest_landed_cost`, `is_best_score`, weights.
* `export_service.py`: CSV + XLSX (openpyxl) for a single RFQ comparison and for
  the PO list; deterministic headers, INR numbers as numbers, `Invoice`-style
  filename `vendora-<rfq_code>-comparison.xlsx`.
* `purchase_orders.py`: create PO from a quote (`status=PENDING_APPROVAL`, audit
  `PO_CREATED`), `approve` (role gate: BUYER → 403 with code
  `APPROVAL_ROLE_REQUIRED`; require `confirm: true` else 400; generate PDF via
  `app.pdf.po_generator`, upload via `app.storage.storage_service`, set
  `ISSUED`+`approved_at`+`pdf_storage_key`, audit `PO_APPROVED` including
  `threshold_escalation` flag when `total_amount > org.approval_threshold_amount`),
  `pdf` URL endpoint, `download` (stream bytes), `cancel`, list, export.
* `dashboard.py`: the `DashboardSummary` in §1 (compute real KPIs:
  active RFQs = statuses not in CLOSED/CANCELLED/PO_ISSUED; quotes received;
  pending approvals = POs PENDING_APPROVAL; total PO value; savings = sum over
  decided RFQs of (highest quote − winning quote) / highest; savings_series last
  6 months from approved POs; recent 5 RFQs; pending approval items).
* `quotes.py`: manual create (server-computed landed cost), upload (multipart,
  validates via `app.storage.storage_service.validate_upload`, stores via
  `upload_file`, calls `parse_quote`, persists anomalies/confidence, recalculates
  scores, sets RFQ status `UNDER_REVIEW`, audits), `ingest-text`, status patch,
  file URL.
* `rfqs.py`: create (+optional dispatch), list with filters, detail (rfq +
  vendors + quotes, scores recalculated), patch, dispatch, cancel, comparison,
  export, negotiations list, negotiations draft endpoint (delegates to
  `app.services.orchestration_service.generate_negotiation_drafts` when present,
  else to `app.ai.negotiation_agent.draft_counter_offer` directly while
  persisting `NegotiationDraft` rows itself).
* `vendors.py`: CRUD + archive + categories (distinct categories in org).

Verification you must run and report: import check of every module, plus an
asyncio smoke script against a temp FastAPI app mounting your routers with the
seeded demo org (login as buyer via `app.auth.security.create_access_token`
using a seeded user) that creates a vendor, creates an RFQ, posts a manual quote,
reads comparison, and asserts landed cost = `(unit*qty+freight)*1.18`.

---

## Sub-Agent 3 — AI Quote Parser & Negotiation Engine

**Ownership (create/edit only):** everything under `backend/app/ai/`.

Deliver:
1. `llm_client.py` — `async complete_json(*, system_prompt, user_prompt: str,
   images: list[tuple[bytes,str]] | None = None, schema_hint: str | None = None)
   -> LLMResult(text, model, used_mock, latency_ms)` supporting Gemini
   (`generativelanguage.googleapis.com` `generateContent`, `responseMimeType:
   application/json`) and OpenAI (`/v1/chat/completions`, `response_format
   json_object`), selected by `settings.ai_provider`; `httpx.AsyncClient`
   timeout `settings.ai_timeout_seconds`; exponential backoff with jitter
   (`settings.ai_max_retries`, retry on 429/5xx/timeouts only);
   `MOCK_AI=true` (or missing API key) returns a deterministic mock payload
   without any network call. Expose `class LLMError`, `is_mock_mode()`,
   `extract_json(text) -> dict` (tolerates ```json fences, leading prose).
2. `quote_parser.py` — `ParsedQuote` dataclass + `async parse_quote(...)`
   handling (a) plain text, (b) PDF bytes via `pypdf` text extraction, (c)
   XLSX/CSV via `openpyxl`/`csv` (find the header row containing price/rate
   columns), (d) image bytes (mock OCR path: raises a typed
   `UnsupportedDocumentError` with a helpful message when `MOCK_AI=true`, else
   sends the image to the multimodal LLM). Build the prompt from the RFQ
   context (item, quantity, unit, deadline, budget) + vendor name. Enforce the
   JSON schema, coerce numbers (`Decimal`, strip ₹/commas/"per kg"), parse
   validity dates (`DD/MM/YYYY`, `DD-MMM-YYYY`, ISO), and compute
   `confidence_score` deterministically from field completeness, source type and
   regex-vs-LLM agreement (never random). `evaluate_anomalies(*, parsed, rfq,
   gst_expected=18)` returns the contract `Anomaly` dicts with codes
   `MISSING_GST|HIGH_FREIGHT|DELIVERY_PAST_DEADLINE|OVER_TARGET_BUDGET|LEAD_TIME_TIGHT|LOW_CONFIDENCE|MISSING_FIELD|UNIT_MISMATCH`
   (thresholds from `app.services.costing`: freight > 15% of subtotal, price >
   target_budget*1.25, delivery_days > days_to_deadline, GST missing/≠18).
   Must never raise for messy input — return `None` fields + anomalies +
   low confidence instead.
3. `mock_payloads.py` — 6 realistic Indian B2B vendor replies (2 easy email,
   2 messy WhatsApp/Hinglish, 1 Excel-ish table text, 1 with a deliberate
   anomaly) used by `MOCK_AI` and by the dev simulator. Include one with the
   vendor's own price table for the seeded "MS Angle" RFQ.
4. `negotiation_agent.py` — `NegotiationMessage` + `async draft_counter_offer(...)`
   producing polite, leverage-backed counter-offers for the top 2–3 vendors,
   **never naming competing vendors** (assert-free prompt + a
   `redact_competitor_names(body, other_vendor_names)` safety pass), with
   `Tone.ENGLISH` and `Tone.HINGLISH` variants, a concrete target price
   (`benchmark * 0.97`-ish rounded to the rupee, clamped to ≤ current price),
   savings framing ("₹X on Y units"), delivery/credit asks, a 48-hour validity
   request, and a sign-off from the buyer org. Deterministic `fallback_counter_offer`
   used in `MOCK_AI` mode. Subject lines under 90 chars.

Verification you must run and report: pure-python script exercising
`parse_quote` on (i) raw text, (ii) a generated PDF (build one with reportlab),
(iii) a generated XLSX (openpyxl), and (iv) messiest mock reply; assert
`MOCK_AI=true` makes zero network calls (monkeypatch httpx and assert not
called), plus anomaly code coverage for all 4 danger/warning paths and both
tones of `draft_counter_offer` (including the no-competitor-name assertion).

---

## Sub-Agent 4 — Storage, Dispatch, Webhooks, PO PDF

**Ownership (create/edit only):** everything under `backend/app/storage/`,
`backend/app/integrations/`, `backend/app/pdf/`.

Deliver:
1. `app/storage/storage_service.py` — `ALLOWED_MIME_TYPES` (PDF, XLSX, CSV, PNG,
   JPG/JPEG; also accept `application/octet-stream` only when the extension is
   allowlisted), `MAX_UPLOAD_BYTES` from settings, `validate_upload(filename,
   content, declared_mime) -> (sanitized_name, mime)` raising
   `StorageError(status_code=415|413)` with machine `code`
   (`UNSUPPORTED_FILE_TYPE`/`FILE_TOO_LARGE`/`EMPTY_FILE`), magic-byte sniffing
   for PDF/PNG/JPG/XLSX(zip)/CSV(text), `build_key(*, org_id, prefix, filename)`
   → `org/<org_id>/<prefix>/<yyyymm>/<uuid8>-<sanitized>`; `async upload_file`,
   `read_file`, `get_download_url` (S3 presigned when `storage_backend=s3`,
   otherwise a local `/api/v1/files/...`-friendly signed path OR a `file://`
   path — implement `LOCAL` as an HMAC-signed, time-limited URL served by the
   backend: expose `verify_local_url(key, expires, signature) -> bool` and
   `local_file_path(key) -> Path` with strict path-traversal protection),
   `delete_file`, `storage_backend()`. Also a thin `router` for
   `GET /files/{key:path}` (signed local download) if you choose the signed-URL
   mode — name it `app/storage/downlink.py` and export `router` there.
2. `app/integrations/email_client.py` — `SendResult`, `async send_email(...)`
   (Resend HTTP API when `RESEND_API_KEY`, else SMTP via `smtplib` in a thread
   when `SMTP_HOST`, else mock), `MOCK_EXTERNAL=true` → log a structured mock
   line, return `SendResult(ok=True, mock=True, reference="MOCK-EMAIL-…")` and
   never touch the network. HTML body helper for RFQ dispatch (uses the Vendora
   navy/blue identity, tracking code and deadline) + plain-text fallback.
3. `app/integrations/whatsapp_client.py` — Meta Cloud API
   `POST /{version}/{phone_number_id}/messages` with bearer token, `normalise_phone`
   (E.164, strips spaces/dashes/leading 0, prefixes 91 for 10-digit Indian
   numbers), retries with backoff, mock mode, `verify_webhook_signature(raw_body,
   header)` = `hmac.compare_digest` of `sha256=` + hex HMAC-SHA256 with
   `WHATSAPP_WEBHOOK_SECRET`, and `verify_challenge(mode, token, challenge)`.
4. `app/integrations/webhook_router.py` — `router` (no prefix) implementing
   `GET/POST /webhooks/whatsapp`, `POST /webhooks/email`,
   `POST /webhooks/inbound-email`. Signature verification skipped only when
   `MOCK_EXTERNAL=true`; otherwise 401 with code `INVALID_SIGNATURE`. Normalise
   both native Meta `entry[].changes[].value.messages[]` and the canonical
   payload; decode base64 attachments → `upload_file`; match RFQ by code in
   subject/body then vendor by email/whatsapp inside the org; persist the quote
   by calling `app.services.orchestration_service.ingest_quote` inside a
   `try/except ImportError` fallback that writes the `Quote` row itself
   (landed cost via `app.services.costing`) when the orchestrator module is not
   yet present. Return the contract response; unmatched → `202 {matched:false,…}`.
   Content-Type tolerant (Meta sends JSON; email parsers may send form data —
   accept `application/x-www-form-urlencoded` and raw JSON).
5. `app/pdf/po_generator.py` — `async generate_po_pdf(*, po, rfq, quote, vendor,
   organization, approver_name, output_dir=None) -> (bytes, filename)` with
   ReportLab platypus: Vendora-branded header ("Generated via Vendora" footer,
   `#0F172A`/`#2563EB` palette), buyer org block with GSTIN + address, vendor
   block with GSTIN, PO number/date, RFQ code + item + HSN placeholder-free
   "Item description" table (qty, unit, unit price, taxable value), subtotal,
   freight, CGST/SGST split (half of GST each) + total, credit terms, delivery
   date (`today + delivery_days`), approver name/designation, bank/terms notes,
   and a validity/terms block. Amounts in Indian digit grouping (₹1,45,000.00)
   with a small `inr_words()` helper (Indian numbering: lakh/crore). Deterministic,
   no external assets, A4, ≤2 pages.

Verification you must run and report: script that (a) round-trips
upload → read → signed URL → verify (and rejects a traversal key, a 11 MB file
and a `.exe`), (b) signature-verifies a Meta-shaped webhook body (valid +
invalid), (c) generates a PO PDF from the seeded demo data and asserts
`%PDF` magic, page count ≥1, and that extracted text (pypdf) contains the PO
number, buyer GSTIN and "Generated via Vendora".

---

## Sub-Agent 5 — Next.js Vendora UI

**Ownership (create/edit only):** everything under `frontend/src/` **except**
`frontend/src/lib/api.ts`, `frontend/src/types/api.ts`, `frontend/src/app/globals.css`,
`frontend/tailwind.config.ts`, `frontend/src/app/layout.tsx` (already provided;
edit only if strictly required, and report it). You may create
`frontend/src/lib/{cn,format,constants}.ts` **only if they do not exist** (they
do — use them as-is) and any new file under `src/components/`, `src/app/`.

Hard constraint: build the UI against the typed `api` client in
`src/lib/api.ts` and the types in `src/types/api.ts`. No `fetch` calls to
absolute hosts. No new npm dependencies.

Routes to deliver (App Router):
* `src/app/page.tsx` — redirect to `/dashboard` (or `/login` when no session).
* `src/app/(auth)/login/page.tsx`, `src/app/(auth)/register/page.tsx` —
  split-screen: left = Vendora brand panel (`#0F172A` field, minimal SVG mark,
  three value bullets), right = form on white card, crisp 1px border, inline
  field errors from `ApiError.fields`, disabled/pending button state, link to the
  other page. Register collects org name, GSTIN, address, full name, email,
  password + "Approval threshold (₹)".
* `src/app/(app)/layout.tsx` — the SaaS shell: fixed 240px white sidebar
  (Vendora mark + wordmark, nav: Dashboard, RFQs, Vendors, Purchase Orders,
  Team & Settings; active item with `#2563EB` 3px left indicator and
  `brand-soft` fill; bottom user card with role pill + sign out), top bar
  (page title slot, search stub, "New RFQ" primary CTA, notification bell),
  `p-6` canvas. Must be a client component using a session hook
  (`src/lib/useSession.ts` → `{user, org, loading, signOut, refresh}` listening
  to `vendora:session`), redirect to `/login` when unauthenticated, and gate
  role-specific controls (BUYER/APPROVER/ADMIN).
* `src/app/(app)/dashboard/page.tsx` — 4 KPI cards (Active RFQs, Quotes
  Received, Avg. Savings %, Pending Approvals) with tabular-nums + trend hint,
  savings summary card with a pure-SVG sparkline/bar chart (`savings_series`),
  recent RFQs table, pending-approval queue with role-gated Approve action,
  skeleton loaders, empty states with one primary CTA.
* `src/app/(app)/rfqs/page.tsx` — RFQ list: search, status filter chips, table
  (`rfq_code` mono, item, qty, deadline with tight-deadline warning pill, vendor
  count, quotes, lowest landed cost right-aligned, status pill), row → detail,
  "New RFQ" CTA.
* `src/app/(app)/rfqs/new/page.tsx` — 3-step wizard (Details → Vendors &
  channels → Review) with per-step validation, unit/budget/deadline inputs,
  multi-select vendor checkbox list with search, Email/WhatsApp/BOTH toggle,
  dispatch-now switch, review summary, submit → detail page.
* `src/app/(app)/rfqs/[id]/page.tsx` — the centrepiece: header (code, title,
  status pill, deadline, budget, dispatched vendors with channel badges),
  **comparison matrix** table (sticky header, vendor rows, unit price, freight,
  GST %, landed cost, credit, delivery, AI score bar, confidence, anomaly
  icons; green `#059669` ring/badge for lowest landed cost; blue `#2563EB` for
  best AI score; red `#DC2626` anomaly badges with tooltips), savings callout
  ("₹42,500 saved vs. highest quote"), actions: Export (CSV/XLSX menu), Upload
  quote (modal with vendor select, drag/drop file, MIME+10MB client validation,
  or paste-text tab), "Draft counter-offers" → right **slide-over drawer**
  (English/Hinglish toggle, editable message body, target price, per-vendor
  cards, Send button that requires a confirm step), "Approve & Generate PO"
  (role-gated: BUYER sees a disabled action with tooltip "Requires APPROVER or
  ADMIN"), quote list with parse status/confidence, dev-only "Simulate vendor
  reply" button (only when `process.env.NODE_ENV !== 'production'`) that posts to
  `api.simulateVendorReply` and refreshes the matrix.
* `src/app/(app)/vendors/page.tsx` — searchable/filterable vendor table
  (TanStack Table v8 client-side sorting), rating badge (stars + numeric),
  category/city, add/edit modal (validated), archive confirm.
* `src/app/(app)/purchase-orders/page.tsx` — PO list (mono PO number, RFQ code,
  vendor, total right-aligned, status pill, approved by/at), filters, download
  PDF action (`api.purchaseOrderPdfBlob` → object URL), export CSV/XLSX.
  `src/app/(app)/purchase-orders/[id]/page.tsx` — PO detail with approval
  timeline, role-gated approve/cancel, PDF preview/download.
* `src/app/(app)/settings/page.tsx` — org profile form (name, GSTIN, address,
  currency, approval threshold), team table with invite modal (role select,
  generated temp password reveal), activate/deactivate, role matrix explainer,
  **audit trail** table (action, entity, user, time) with filters.
* Shared components under `src/components/` (skeletons, empty states, StatusPill,
  Toast provider + hook, ConfirmDialog, SlideOver, Modal, DataTable helper,
  PageHeader, KpiCard, MoneyText, AnomalyBadge, VendorRating, Tabs, Chart).
  Use lucide-react icons only.

Design-system compliance checklist (must all hold): tokens only from the
palette; `rounded-card`/`rounded-control`; `1px #E2E8F0` borders; no box-shadow
heavier than the provided `shadow-popover`; `p-6` canvas, `p-5` cards; page
title 24/600 tracking-tight; table headers 12px uppercase tracking-wider
`#475569`; numeric columns right-aligned `font-mono tabular-nums`; currency via
`formatMoney`; skeletons (never spinners); helpful empty states; responsive at
tablet (sidebar collapses to icon rail) and mobile (overlay sidebar, stacked
cards, horizontally scrollable tables); keyboard-accessible drawers/modals
(Escape closes, focus trap basics), `aria-*` labels.

Verification you must run and report: `npx tsc --noEmit` (zero errors) and
`npx next build` (zero errors, all routes listed). The app must render without a
running backend (skeletons → error banners with retry, never a white screen).

---

## Addendum A (applies to all sub-agents)

* `backend/app/services/errors.py` already exists and is **read-only** for you.
  Import `VendoraHTTPError`, `not_found`, `forbidden`, `bad_request`, `conflict`,
  `unprocessable`, `service_unavailable` from it. The orchestrator's
  `app/main.py` registers the handler that renders the contract error envelope.
  Prefer raising `VendoraHTTPError` in new code; existing `HTTPException` usage
  is also handled.
* `frontend/src/lib/{cn,format,constants}.ts` already exist — import them, do not
  duplicate helpers.
* When you finish, output a short report: files created, interfaces exported,
  verification commands + their exact output, and anything the orchestrator must
  wire (router variables, exception handlers, mounts).
