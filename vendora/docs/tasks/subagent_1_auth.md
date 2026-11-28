# Sub-Agent 1 — Auth, RBAC, Audit Logs, Observability

You are building one module of **Vendora**, a production multi-tenant B2B procurement SaaS.
Project root: `/home/user/Vendora-ai/vendora`. Backend: `backend/`, venv python:
`/home/user/Vendora-ai/vendora/.venv/bin/python`.

**Read first (mandatory):**
1. `vendora/docs/SUBAGENT_BRIEF.md` — global rules + foundation inventory.
2. `vendora/docs/api_contract.md` — LOCKED API surface (§0, §1, §2.1–§2.4, §3).
3. `vendora/docs/phase2_brief.md` — **your section: "Sub-Agent 1"** plus Addendum A.

Then build exactly what Sub-Agent 1's section specifies, inside your ownership
boundary only:

```
backend/app/api/auth.py
backend/app/api/org.py
backend/app/api/audit.py
backend/app/api/health.py
backend/app/middleware/            (request_context.py, rate_limit.py, security.py)
backend/app/services/audit_service.py
backend/app/schemas/common.py
backend/app/schemas/auth.py
backend/app/schemas/org.py
```

Never edit: `app/main.py`, `app/models.py`, `app/db.py`, `app/config.py`,
`app/enums.py`, `app/auth/*`, `app/services/costing.py`, `app/services/errors.py`,
`app/schemas/__init__.py`, other `app/api/*` modules, `backend/tests/`,
`frontend/`.

Key facts you must rely on (already implemented, do not change):
* `app.config.settings`: `jwt_secret`, `access_token_expire_minutes`,
  `refresh_token_expire_days`, `cors_origin_list`, `rate_limit_per_minute`,
  `redis_url`, `app_name`, `api_version`, `env`, `is_production`, `mock_ai`,
  `mock_external`, `storage_backend`, `whatsapp_verify_token`.
* `app.models`: `Organization`, `User`, `AuditLog` (+ `created_at` from
  `TimestampMixin`), `app.enums.UserRole`, `app.enums.AuditAction`.
* `app.auth.security`: `hash_password`, `verify_password`,
  `create_access_token(user_id=..., org_id=..., role=...)`,
  `create_refresh_token(...)`, `decode_token(token, expected_type="access"|"refresh")`,
  `TokenError`, `access_token_expires_in()`.
* `app.auth.dependencies`: `get_current_user`, `get_current_org`,
  `require_roles([...])`, `ACCESS_COOKIE_NAME`, aliases `CurrentUser`,
  `CurrentOrg`, `DbSession`, `AdminUser`.
* `app.db.get_db`, `app.utils.utcnow`.
* `app.services.errors` (read-only, in Addendum A).

Quality bar: production-ready, typed, async, no stubs/TODOs/placeholders, no
hardcoded secrets, tenant isolation on every query, audit every mutation,
docstrings on public functions. `ruff`-clean-ish style (110 cols).

Verification (run and paste results into your report):
1. `cd /home/user/Vendora-ai/vendora/backend && ../.venv/bin/python -c "from app.api import auth, org, audit, health; from app.middleware.rate_limit import RateLimitMiddleware; from app.middleware.request_context import RequestContextMiddleware; from app.middleware.security import build_cors_kwargs; print('imports ok')"`
2. An asyncio script (write it to `/tmp/verify_sa1.py`, do **not** put throwaway
   files in the repo) that mounts your routers on a temporary FastAPI app with
   `httpx.AsyncClient(transport=ASGITransport(app=...))` and the real dev DB
   (`DATABASE_URL=postgresql+asyncpg://postgres:@/vendora?host=/tmp/pgdata`,
   already in `vendora/.env`), then proves:
   register (new org) → 200/201; login → tokens; `/auth/me` → user+org;
   `/auth/refresh` → new tokens; wrong-type token rejected; `/org/users` invite
   → 201 with `temporary_password`; invited user logs in; a second registered
   org gets 404/empty isolation for the first org's user id; BUYER cannot POST
   `/org/users` (403); `/audit-logs` returns the recorded actions; `/health` and
   `/ready` OK. Clean up the orgs your script creates.
3. Report the exact JSON shapes you return (one sample per endpoint) so the
   orchestrator can sanity-check against the contract.

Final report format: summary, files, exported routers (`auth.router`,
`org.router`, `audit.router`, `health.router` or `health.health_router` — state
the exact attribute names and prefixes you used), verification output, and any
handoff notes for `app/main.py` wiring.
