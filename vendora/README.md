# Vendora

**Autonomous B2B procurement & RFQ agent.** Vendora runs the whole sourcing cycle —
dispatch → vendor replies → AI quote parsing → landed-cost comparison → counter-offer
drafting → approval → GST-compliant purchase order — inside a multi-tenant workspace,
with a human signing off every binding commitment.

```
Next.js 15 (App Router)  ──►  FastAPI (Python 3.12)  ──►  PostgreSQL 16 + Redis 7
      :3000                        :8000                    Docker Compose
```

Runs offline out of the box: `MOCK_AI=true`, `MOCK_EXTERNAL=true`, `STORAGE_BACKEND=local`.

---

## Why it exists

Buyers spend their week re-typing vendor quotations. Vendors answer by email, WhatsApp,
Excel and scanned PDF — each in a different format, some missing GST, some quoting per-kg
while the RFQ asked per-tonne. The expensive part is not sending the RFQ; it is comparing
what comes back honestly, and then chasing a better price without losing the audit trail.

Vendora does the clerical work and shows its reasoning:

| Pain | What Vendora does |
| --- | --- |
| Quotes arrive in any format | Parser extracts unit price, GST, freight, credit days and lead time from PDF, XLSX, CSV, images and Hinglish WhatsApp text, with a confidence score and anomaly flags |
| "Lowest price" is a trap | Landed cost = (unit × qty + freight) × (1 + GST), then a weighted score: **50 % cost, 25 % delivery, 15 % rating, 10 % credit** |
| Negotiation needs tact + data | Counter-offers drafted against the best *per-unit* benchmark, in English or Hinglish, never below an 88 % floor |
| Approvals leak | POs above the org threshold need the APPROVER role **and** an explicit `confirm: true`; everything is written to an audit log |
| Compliance paperwork | PO PDF with both GSTINs, CGST/SGST split, amount in words, approver name |

## Feature tour

* **Dashboard** — active RFQs, quote coverage, approval queue, monthly realised savings, average savings %.
* **RFQs** — create in a slide-over, pick up to 10 vendors, dispatch by email/WhatsApp/both, live deadline pressure.
* **Comparison matrix** — landed cost, weighted score, delivery, credit, rating, anomaly badges, CSV/XLSX export.
* **Quotes** — upload a file, paste a WhatsApp message, or key it in; every quote keeps its raw text and parsed confidence.
* **Negotiation** — AI drafts, you edit, you press send. Draft → sent → accepted/declined, all audited.
* **Purchase orders** — draft from the winning quote, threshold-aware approval, PDF download, audit timeline, re-print any time.
* **Settings** — company profile + approval limit, team management (invite, role change, deactivate), role matrix.
* **Dev simulator** — `POST /api/v1/dev/simulate-vendor-reply` feeds a realistic reply through the *real* ingestion pipeline, so a full demo takes seconds. 404s in production.

## Architecture

```
vendora/
├── backend/                    FastAPI · SQLAlchemy 2.0 async · Pydantic v2 · Alembic
│   ├── app/
│   │   ├── api/                auth, org/team, vendors, rfqs, quotes, negotiations,
│   │   │                       purchase_orders, dashboard, audit, health, dev_simulator
│   │   ├── ai/                 llm_client (mock/real), quote_parser, negotiation_agent,
│   │   │                       prompts, mock_payloads
│   │   ├── services/           rfq, quote, scoring, costing, negotiation, purchase_order,
│   │   │                       orchestration, export, audit, errors
│   │   ├── integrations/       email (Resend/SMTP), WhatsApp Cloud API, webhook router
│   │   ├── storage/            local + S3, upload validation, signed downloads
│   │   ├── pdf/                GST-compliant PO renderer + rupees-in-words
│   │   ├── middleware/         request context (JSON logs, X-Request-ID), rate limit, CORS/headers
│   │   ├── auth/               bcrypt/Argon2id, JWT access+refresh, role dependencies
│   │   ├── models.py           orgs, users, vendors, rfqs, rfq_vendors, quotes,
│   │   │                       negotiations, purchase_orders, audit_logs
│   │   └── main.py             app factory, error envelope, router registry
│   ├── alembic/versions/       0001 initial · 0002 quote quantity · 0003 tenant FK hardening
│   └── tests/                  52 tests: RBAC, tenancy, costings, documents, AI, config guards
├── frontend/                   Next.js 15 App Router · TypeScript · Tailwind · Lucide · TanStack Table
│   └── src/
│       ├── app/(auth)/         login, register
│       ├── app/(app)/          dashboard, rfqs, rfqs/[id], vendors, purchase-orders,
│       │                       purchase-orders/[id], settings
│       ├── components/         ui primitives (skeletons, drawers, modals, toasts), layout, rfq, po
│       └── lib/                api client (refresh + retry), session, capabilities, format, constants
├── docs/                       api_contract.md (LOCKED) · security.md · deployment.md · briefs
├── scripts/                    seed.py · smoke_test.py
├── infra/                      Caddyfile (TLS reverse proxy)
├── docker-compose.yml          dev: PG16 + Redis7 + API + web
└── docker-compose.prod.yml     prod: + secrets gate, resource limits, optional Caddy/TLS
```

**Request path.** The browser only ever calls its own origin (`/api/v1/...`); Next.js
rewrites proxy to FastAPI server-side. No CORS for the web app, no second hostname, no
token ever leaves the user's browser except to the API.

**Tenant isolation.** Every table carries `org_id`; child tables add composite
`(id, org_id)` foreign keys so a crafted `INSERT` cannot cross tenants. Foreign identifiers
return 404, not 403 — even record *existence* is tenancy data.

**Human in the loop.** Nothing binding is automatic: counter-offers require an explicit
send, POs require `confirm: true` plus the right role above the threshold.

## Role matrix

| Capability | ADMIN | BUYER | APPROVER |
| --- | :--: | :--: | :--: |
| Vendors — create / edit / archive | ✅ | ✅ | — |
| RFQs — create, dispatch, cancel | ✅ | ✅ | — |
| Quotes — upload, parse, shortlist | ✅ | ✅ | — |
| Comparison matrix & exports | ✅ | ✅ | ✅ |
| Counter-offers — draft | ✅ | ✅ | — |
| Counter-offers — send | ✅ | ✅ | — |
| Purchase orders — create | ✅ | ✅ | — |
| Purchase orders — approve | ✅ | — | ✅ |
| Team & approval limit | ✅ | — | — |
| Audit trail | ✅ | ✅ | ✅ |

Enforced in the API (`require_roles`), not in the UI. Approving above
`Organization.approval_threshold_amount` logs `threshold_escalation: true`.

## Quick start (5 minutes)

### Option A — Docker (one command)

```bash
cd vendora
cp .env.example .env            # local defaults already work
docker compose up --build
```

* Web → <http://localhost:3000> · API docs → <http://localhost:8000/docs>
* Migrations and demo seeding run automatically on first boot.

### Option B — local processes

```bash
cd vendora
cp .env.example .env

# Postgres 16 + Redis 7 (or point DATABASE_URL / REDIS_URL elsewhere)
docker compose up -d db redis

python -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements-dev.txt

cd backend
alembic upgrade head
python ../scripts/seed.py --reset-demo      # demo org, 3 users, 8 vendors, 2 RFQs, quotes
uvicorn app.main:app --reload --port 8000   # API

cd ../frontend
npm install
npm run dev                                 # web on :3000
```

### Sign in

Password for all three demo users: **`Vendora@2026`**

| Role | Email | What to try |
| --- | --- | --- |
| ADMIN | `admin@northforge.example` | everything, incl. Settings & approval limit |
| BUYER | `buyer@northforge.example` | create RFQ, upload quote, draft counter-offer |
| APPROVER | `approver@northforge.example` | approve the PO the buyer just raised |

The login screen has one-click buttons for each role.

## Demo walkthrough (under 2 minutes)

1. Sign in as **BUYER** → **RFQs** → **New RFQ**.
   Title *"MS Angle 50x50x5mm — Q1"*, item *MS Angle 50x50x5mm*, 1200 KG, select 3 vendors,
   channels **Email + WhatsApp**, dispatch now.
2. On the RFQ page, press **Simulate reply** twice (once *Clean*, once *Messy*, attach a PDF).
   Watch the matrix fill: landed cost, weighted score, anomaly flags.
3. Press **Draft** (Hinglish) in the Negotiation card → edit if you like → **Send**.
4. Press **Award to …** → a purchase order is created `PENDING_APPROVAL`.
5. Sign out, sign in as **APPROVER** → approve with the confirmation checkbox → **PDF** downloads.
6. Still as APPROVER, look at the PO's audit trail: created → approved → PDF generated, with
   the threshold escalation recorded.
7. Sign in as **BUYER** and try to approve the next PO → `403 APPROVAL_ROLE_REQUIRED`.

## Tests

```bash
cd vendora/backend
python -m pytest -q          # 52 tests
ruff check . && ruff format --check .
```

| Suite | Covers |
| --- | --- |
| `test_auth_rbac.py` | login/refresh rotation, role enforcement, last-admin protection, inactive users |
| `test_tenant_isolation.py` | cross-tenant reads/writes 404 on every entity, incl. the simulator |
| `test_procurement_flow.py` | full lifecycle + approval threshold escalation metadata |
| `test_costings.py` | landed-cost maths, weighted scoring, penalised delivery |
| `test_documents.py` | upload validation matrix, filename sanitisation, path traversal, signed URLs, GST PDF contents, webhook signatures |
| `test_ai_layer.py` | parser across formats + anomaly codes, negotiation floors, redaction |
| `test_config_guards.py` | production refuses placeholder secrets, wildcard CORS, mock integrations, local storage |

End-to-end against a live API (also used in CI against a preview deployment):

```bash
python scripts/smoke_test.py                            # 40 checks, ~2s
python scripts/smoke_test.py --api https://api.example.com --readonly   # prod-safe
```

Frontend:

```bash
cd vendora/frontend
npx tsc --noEmit
npm run build
```

## Design system

The UI is a strict token system (`tailwind.config.ts` + `globals.css`), not ad-hoc styling.

| Token | Value | Usage |
| --- | --- | --- |
| canvas | `#F8FAFC` | app background |
| surface | `#FFFFFF` | cards, sidebar, tables |
| border | `#E2E8F0` | 1 px hairlines instead of shadows |
| ink | `#0F172A` | primary text **and** primary buttons |
| accent | `#2563EB` | links, active nav, selection |
| success / soft | `#059669` / `#ECFDF5` | issued, savings |
| warning / soft | `#D97706` / `#FFFBEB` | pending approval, above threshold |
| danger / soft | `#DC2626` / `#FEF2F2` | cancelled, rejected, destructive |
| secondary / muted | `#475569` / `#94A3B8` | body copy / metadata |

Inter + JetBrains Mono (tabular numerals), type scale 24/16/14/12 px, right-aligned numeric
columns, `p-6` canvas, `p-5` cards with `rounded-xl`, `rounded-lg` buttons, 240 px white
sidebar, sticky headers, slide-over drawers for creation, and **skeletons instead of spinners**
everywhere.

## Configuration

`.env.example` is split into **§1 local dev defaults** (zero credentials) and **§2 production
keys** (commented placeholders). Highlights:

| Variable | Dev default | Production |
| --- | --- | --- |
| `ENV` | `development` | `production` (enables the boot-time security gate) |
| `DATABASE_URL` | compose Postgres | managed Postgres 16 |
| `JWT_SECRET` | placeholder | 32+ random bytes (refused otherwise) |
| `MOCK_AI` / `MOCK_EXTERNAL` | `true` | `false` |
| `STORAGE_BACKEND` | `local` | `s3` |
| `AI_PROVIDER` / `GEMINI_API_KEY` | mock | Gemini or OpenAI |
| `RESEND_API_KEY` or `SMTP_*` | mock inbox | real email |
| `WHATSAPP_*` | mock | Meta Cloud API + webhook secret |
| `CORS_ORIGINS` | localhost | exactly the web origin |

In production the API **refuses to start** if any of that is unsafe — see
[`docs/security.md`](docs/security.md).

## Deployment

Step-by-step for Vercel + Render, single-VPS Docker Compose with Caddy, and generic
Kubernetes/ECS, plus a go-live checklist and troubleshooting table:
[`docs/deployment.md`](docs/deployment.md).

## API

The contract is locked in [`docs/api_contract.md`](docs/api_contract.md) (v1). 63 routes,
envelope on every response, `{detail, code, fields}` on every error.

```
POST   /api/v1/auth/register | login | refresh | logout
GET    /api/v1/auth/me
GET    /api/v1/org                    PATCH /api/v1/org
GET    /api/v1/org/users              POST/PATCH/DELETE /api/v1/org/users[/{id}]
GET    /api/v1/vendors                POST /api/v1/vendors      PATCH/DELETE /{id}
GET    /api/v1/rfqs                   POST /api/v1/rfqs         GET/PATCH /{id}
POST   /api/v1/rfqs/{id}/dispatch     POST /{id}/cancel         GET /{id}/comparison
GET    /api/v1/rfqs/{id}/export       GET  /{id}/negotiations   POST /{id}/negotiations/draft
GET    /api/v1/rfqs/{id}/quotes       POST /{id}/quotes         POST /{id}/quotes/upload
POST   /api/v1/quotes/ingest-text     GET/PATCH /api/v1/quotes/{id}[/status]
PATCH  /api/v1/negotiations/{id}      POST /api/v1/negotiations/{id}/send
GET    /api/v1/purchase-orders        POST /api/v1/purchase-orders
POST   /api/v1/purchase-orders/{id}/approve | cancel
GET    /api/v1/purchase-orders/{id}/download | pdf | export
GET    /api/v1/dashboard/summary      GET /api/v1/audit-logs    GET /api/v1/meta
POST   /webhooks/email | whatsapp     GET /webhooks/whatsapp   GET /health | /ready
POST   /api/v1/dev/simulate-vendor-reply   (development only, 404 in production)
```

## Tech choices worth knowing

* **SQLAlchemy 2.0 async** end to end; every query is tenant-scoped, and relationships are
  eager-loaded where the response needs them (no lazy-load surprises in async code).
* **Deterministic mock layer** — `MOCK_AI` uses a rule-based parser with per-file-type
  confidence, so demos and tests are reproducible; production swaps in Gemini/OpenAI behind
  the same interface.
* **Vendor-varied simulated replies** — each vendor quotes a different rate/freight/terms, so
  the comparison matrix shows a genuine spread instead of a tie.
* **Zod-free, dependency-light UI** — hand-rolled `<SlideOver>`, `<Modal>`, `<Toaster>`,
  skeletons and a thin TanStack wrapper keep the bundle at 124–139 kB first load.
* **Errors are uniform** — `VendoraHTTPError(status, detail, code, fields)` and one envelope;
  the frontend maps `code` to actionable messages (`APPROVAL_ROLE_REQUIRED`,
  `CONFIRMATION_REQUIRED`, `RFQ_CLOSED`, …).

## Security

The stack is hardened for production by default, and `ENV=production` is enforced:

* **Auth & tokens** — bcrypt (12 rounds) or Argon2id password hashing, JWT access/refresh
  tokens with issuer/audience/expiry/JTI, and HttpOnly + Secure + SameSite=Lax cookies.
  Tokens never touch localStorage, so an XSS payload cannot exfiltrate them. Legacy hashes
  are transparently upgraded on the next successful login.
* **Rate limiting** — global per-IP limit (`RATE_LIMIT_PER_MINUTE`), a stricter auth-endpoint
  bucket (`AUTH_RATE_LIMIT_PER_MINUTE`, default 15/min on login/register/refresh), plus a
  hard request-body cap (`MAX_BODY_MB`) and upload cap (`MAX_UPLOAD_MB`) to blunt DoS.
* **Input & file safety** — Pydantic validation on every payload, magic-byte file sniffing
  with a strict MIME/extension allowlist, tenant-namespaced storage keys, path-traversal
  protection on read/write, and HMAC-signed, time-limited download URLs.
* **Tenant isolation** — every query is scoped to the caller's `org_id`; admin/team routes
  are role-gated (`require_roles`), and PO approval enforces the approver role and the
  org's approval threshold.
* **Hardening headers** — CSP, HSTS, `X-Frame-Options: DENY`, `X-Content-Type-Options`,
  `Referrer-Policy`, `Permissions-Policy` and `Cross-Origin-Opener-Policy` on both the API
  and the web app; CORS is locked to the single production origin (wildcard refuses to boot).
* **Surface reduction** — `/docs`, `/redoc`, `/openapi.json` and the dev simulator are
  auto-disabled in production; `/health` and `/meta` stop disclosing runtime configuration.
* **Production boot guard** — the API refuses to start in production with placeholder JWT
  secrets, wildcard CORS, mock integrations, local storage or dev webhook secrets.

## Licence

MIT.
