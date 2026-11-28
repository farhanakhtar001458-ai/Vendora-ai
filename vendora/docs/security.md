# Vendora security model

Vendora is multi-tenant by construction: every row that belongs to a customer carries
`org_id`, and **no query reaches the database without a tenant predicate**. This document
records what is enforced, where, and how to verify it.

---

## 1. Authentication

| Concern | Implementation |
| --- | --- |
| Password hashing | `bcrypt` (cost 12) by default; `argon2id` when `PASSWORD_HASH_SCHEME=argon2` (`app/auth/security.py`) |
| Access token | JWT (HS256), 30 min TTL, claims `sub` (user id), `org_id`, `role`, `type=access`, `jti` |
| Refresh token | JWT, 7 day TTL, `type=refresh`; rotated on every `/auth/refresh` |
| Algorithm pinning | tokens are decoded with `algorithms=[settings.jwt_algorithm]` — `alg: none` is rejected |
| Session lookup | every request re-loads the user and verifies `is_active` + `org_id` still match the token |
| Brute force | `/auth/login` is rate limited (see §5) and returns a generic `INVALID_CREDENTIALS` for unknown email *and* wrong password |

Tokens are stored in `localStorage` by the web client and sent as `Authorization: Bearer`.
There are no cookies, so CSRF is structurally impossible; CORS is restricted (§4).

## 2. Authorisation (RBAC)

Roles are `ADMIN`, `BUYER`, `APPROVER`. Enforcement lives in the API, never in the UI:

| Capability | ADMIN | BUYER | APPROVER |
| --- | --- | --- | --- |
| Manage vendors | ✅ | ✅ | — |
| Create / dispatch / cancel RFQs | ✅ | ✅ | — |
| Upload and parse quotes | ✅ | ✅ | — |
| Draft **and send** counter-offers | ✅ | ✅ | — |
| Create purchase orders | ✅ | ✅ | — |
| Approve purchase orders | ✅ | — | ✅ |
| Manage team & approval limit | ✅ | — | — |
| Read audit trail | ✅ | ✅ | ✅ |

Implemented with FastAPI dependencies in `app/api/*` (`require_roles(...)`), so a forged
UI state still gets `403 APPROVAL_ROLE_REQUIRED`.

**Two guard rails on money movement:**

1. A purchase order above `Organization.approval_threshold_amount` may only be approved by
   an `APPROVER`/`ADMIN`; the escalation is recorded in the audit metadata as
   `threshold_escalation: true` with the threshold that applied.
2. Approving requires an explicit `{"confirm": true}`. Without it the API answers
   `400 CONFIRMATION_REQUIRED`. Likewise, counter-offers are only *drafted* automatically —
   a human must call `/negotiations/{id}/send`. Vendora never issues a binding commitment
   on its own.

## 3. Tenant isolation

* Every table has `org_id NOT NULL` and is queried as `WHERE org_id = :current_org`.
* Child tables (`quotes`, `rfq_vendors`, `purchase_orders`) add **composite foreign keys**
  `(parent_id, org_id) → parent(id, org_id)` (migration `0003_tenant_fk_hardening`), so a
  row cannot reference another tenant's parent even with a hand-crafted `INSERT`.
* Accessing another tenant's identifier returns **404, not 403** — the existence of a
  record is itself tenancy information.
* `tests/test_tenant_isolation.py` proves this for RFQs, quotes, purchase orders, vendors,
  negotiations, audit logs and the dev simulator.

## 4. Transport & headers

* `app/middleware/security.py` adds `X-Content-Type-Options`, `X-Frame-Options: DENY`,
  `Referrer-Policy`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, and HSTS in
  production.
* CORS: explicit origin list. In production exactly **one** origin is accepted (the web
  app) — a wildcard refuses to boot.
* The Next.js server proxies `/api/*` to FastAPI same-origin, so the browser never calls a
  second host and no secret is exposed to the client.

## 5. Abuse control

* `RateLimitMiddleware`: `RATE_LIMIT_PER_MINUTE` (default 240) per IP + route, backed by
  Redis with an in-process fallback. `429` carries `Retry-After` and `X-RateLimit-*`.
* Uploads (`app/storage/storage_service.py`): MIME allowlist PDF/XLSX/CSV/PNG/JPG,
  10 MB cap, magic-byte sniffing (a binary payload declared as CSV is rejected), filename
  sanitisation, keys namespaced `org/<org_id>/…` so one tenant can never read another's file.
* File downloads are served through `/api/v1/files/{key}` with a tenancy check and a
  short-lived signature, never as a raw filesystem path.

## 6. Webhooks

Signature verification is mandatory whenever `MOCK_EXTERNAL=false`:

| Source | Header | Algorithm |
| --- | --- | --- |
| WhatsApp (Meta) | `X-Hub-Signature-256` | HMAC-SHA256 over the raw body with `WHATSAPP_WEBHOOK_SECRET` |
| Inbound email | `X-Inbound-Secret` / `X-Vendora-Signature` | shared secret + HMAC over the body with `INBOUND_EMAIL_SECRET` |

Comparisons use `hmac.compare_digest` (constant time). Requests are read as raw bytes
before parsing so the signature covers exactly what was signed.

## 7. Secrets

* `.env.example` ships in two sections: **local dev defaults** (no real credentials) and
  **production keys** (commented placeholders). No secret is committed.
* `Settings.assert_production_safe()` is a hard gate: with `ENV=production` the API
  **refuses to start** if `JWT_SECRET` is a placeholder or shorter than 32 chars, CORS is
  `*`, `MOCK_AI`/`MOCK_EXTERNAL` are still on, storage is local disk, the webhook secrets
  are `dev-*`, `FRONTEND_URL` is not https, or no email provider is configured.
* `docker-compose.prod.yml` uses `${VAR:?message}`, so compose fails before building if a
  required secret is missing.
* Logs never contain tokens, passwords or full request bodies; provider errors are
  truncated to 300 characters.

## 8. Containers

* Backend and frontend images run as a **non-root** user (`appuser`, uid 10001).
* Frontend runs `read_only` with `tmpfs` for `/tmp` and `.next/cache`.
* `no-new-privileges:true` on both services; no host network; only 8000/3000 (and 80/443
  for the optional Caddy profile) are published.
* The production database is not published on a host port — only the compose network can
  reach it.

## 9. Auditability

`audit_logs` records who did what, on which entity, from which IP, with structured
metadata (`PO_APPROVED` carries `po_number`, `approval_threshold`, `threshold_escalation`).
`log_audit` never raises, so a failed audit write cannot roll back a business transaction —
but it is always attempted inside the same session as the change.

## 10. Dependency & build hygiene

* `next` is pinned to a patched release (15.5.29) — older 15.x has a known CVE.
* `npm audit` / `pip-audit` are part of the release checklist (`docs/deployment.md`).
* Ruff (`ruff.toml`) blocks unused imports, bare excepts in async code and other common
  defects; pytest covers RBAC, tenancy, upload validation, PDF content and config guards.

---

## Verification checklist

```bash
cd backend
python -m pytest -q                       # 51 tests: tenancy, RBAC, PDF, config guards
ruff check . && ruff format --check .

# boot-time secrecy proof
ENV=production JWT_SECRET=short CORS_ORIGINS='*' python -c \
  "from app.config import Settings; print(Settings().assert_production_safe())"
```

Report a vulnerability to `security@vendora.app`. Please do not open a public issue.
