# Vendora — Sub-Agent Build Brief (Phase 2 & Phase 3)

> Read this entirely before writing code. It is the coordination contract that
> keeps parallel work from colliding. The API surface in
> `docs/api_contract.md` is **LOCKED** — do not change it. If something is
> missing, implement the closest documented shape and note it in your final
> report instead of editing the contract.

## 0. Non-negotiable rules

1. **File ownership** — only create/edit files inside your assigned scope. If you
   need a change outside it, report it; do not touch it.
2. **No stubs** — no `TODO`, no `pass  # placeholder`, no fake functions, no
   hardcoded secrets, no unused imports. Every endpoint must work end-to-end.
3. **Tenant isolation** — every query filters `Model.org_id == current_user.org_id`.
   Never accept `org_id` from the client. Cross-tenant lookups return **404**.
4. **Python 3.12 / FastAPI / SQLAlchemy 2.0 async / Pydantic v2** conventions:
   `Mapped[...]`, `select()`, `await db.execute()`, `AsyncSession`. Money is
   `Decimal` in the DB and `float` in JSON (2 dp), computed with `app.services.costing`.
5. **Frontend**: Next.js 15 App Router, TypeScript strict, Tailwind tokens from
   Section 3 only (no ad-hoc hex values except token definitions). Light-first,
   `1px #E2E8F0` borders, no heavy shadows, no gradients.
6. **Verification before you finish** (run and paste results):
   * backend: `cd backend && ../.venv/bin/python -c "import app.main"` (or your
     module import check) and the tests you were asked to write.
   * frontend: `cd frontend && npx tsc --noEmit` and `npx next build`.
   Environment is already installed: backend venv at `vendora/.venv`, frontend
   `node_modules` present. **No network access** — never add new dependencies;
   everything you need is installed. (Installed frontend deps: next 15.5,
   react 19, tailwind 3.4, lucide-react, @tanstack/react-table, clsx,
   tailwind-merge, @fontsource-variable/inter & /jetbrains-mono.)

## 1. Existing foundation (already built — use it, do not rewrite)

Backend (`vendora/backend/app/`):
* `config.py` — `settings` (all env knobs, `is_production`, `mock_ai`,
  `mock_external`, `storage_backend`, `local_storage_path`, `max_upload_bytes`,
  `cors_origin_list`).
* `db.py` — `Base`, `engine`, `SessionLocal`, `get_db()`.
* `models.py` — 9 tables. Composite `(id, org_id)` FKs enforce tenant integrity.
* `schemas/__init__.py` — empty; **Sub-Agent 2 owns all schemas**.
* `enums.py` — all enums incl. `AuditAction` values.
* `utils.py` — `utcnow`, `money`, `sanitize_filename`, `storage_key`, `percent`.
* `auth/security.py` — `hash_password`, `verify_password`, `create_access_token`,
  `create_refresh_token`, `decode_token`, `TokenError`, `access_token_expires_in`.
* `auth/dependencies.py` — `get_current_user`, `get_current_org`,
  `require_roles([...])`, `ACCESS_COOKIE_NAME`, aliases `CurrentUser`,
  `CurrentOrg`, `DbSession`, `AdminUser`, `BuyerUser`, `ApproverUser`.
* `services/costing.py` — `compute_landed_cost`, `landed_cost_breakdown`,
  `score_candidates`, `ScoreCandidate`, `ScoreResult`, `SCORE_WEIGHTS`,
  `FREIGHT_ANOMALY_RATIO`, `OVER_BUDGET_TOLERANCE`, `STANDARD_GST_PERCENT`.
* `seeder.py` — `seed_database(session)` demo tenant (org, 3 users, 8 vendors,
  2 RFQs, 4 quotes). Credentials: admin/buyer/approver `@northforge.example`,
  password `Vendora@2026`.
* `alembic/versions/0001_initial_schema.py` — initial migration (do not edit;
  Sub-Agent 2/1 must tell the orchestrator if a schema change is truly needed).
* `app/main.py` — **does not exist yet; the Main Orchestrator owns it.** Do not
  create it. Export `router` objects (e.g. `router = APIRouter(prefix="/vendors",
  tags=["vendors"])`) from each `app/api/*.py` module so they can be mounted.

Frontend (`vendora/frontend/src/`):
* `types/api.ts` — every API type from the contract (import, don't duplicate).
* `lib/api.ts` — `api` object with every endpoint method, `ApiError`,
  `storeSession`, `clearSession`, `getAccessToken`, `cachedUser`, `cachedOrg`,
  `request`/`requestBlob`. **Sub-Agent 7 owns further edits; Sub-Agent 5 must not
  edit it** (call `api.*` only).
* `app/globals.css` — design-system utility classes: `vnd-card`,
  `vnd-card-padded`, `vnd-page`, `vnd-page-title`, `vnd-card-title`, `vnd-label`,
  `vnd-muted`, `vnd-num`, `vnd-btn-primary|secondary|ghost|danger`, `vnd-input`,
  `vnd-textarea`, `vnd-select`, `vnd-table`, `vnd-pill-neutral|accent|success|warning|danger`,
  `vnd-skeleton`, `vnd-nav-item`, `vnd-nav-item-active`.
* `tailwind.config.ts` — colour tokens (`canvas`, `surface`, `border`, `ink`,
  `ink-secondary`, `ink-muted`, `brand`, `accent`, `success`, `warning`,
  `danger` with `.soft`/`.border` variants), fonts, radii (`rounded-card` 12px,
  `rounded-control` 8px), `text-page-title`/`text-card-title`/`text-body`/`text-label`,
  spacing `sidebar` (240px) / `topbar` (64px).
* `app/layout.tsx` — root layout with self-hosted Inter + JetBrains Mono, Vendora
  metadata. `app/page.tsx` — placeholder; Sub-Agent 5 replaces it.
* `next.config.mjs` migrates `/api/*`, `/webhooks/*`, `/health`, `/ready` to the
  backend via rewrites — the browser only calls relative URLs.
