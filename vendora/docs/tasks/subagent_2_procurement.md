# Sub-Agent 2 — Core Procurement API, Landed Cost, Scoring, Exports

You are building one module of **Vendora**, a production multi-tenant B2B procurement SaaS.
Project root: `/home/user/Vendora-ai/vendora`. Backend: `backend/`, venv python:
`/home/user/Vendora-ai/vendora/.venv/bin/python`.

**Read first (mandatory):**
1. `vendora/docs/SUBAGENT_BRIEF.md` — global rules + foundation inventory.
2. `vendora/docs/api_contract.md` — LOCKED API surface (§0, §1, §2.5–§2.10, §3).
3. `vendora/docs/phase2_brief.md` — **your section: "Sub-Agent 2"** plus Addendum A.
4. `vendora/backend/app/models.py`, `app/services/costing.py`,
   `app/seeder.py`, `app/enums.py`, `app/utils.py` — read before coding.

Build exactly what Sub-Agent 2's section specifies, inside your ownership
boundary only:

```
backend/app/schemas/__init__.py  (re-export everything public)
backend/app/schemas/vendor.py, rfq.py, quote.py, purchase_order.py, dashboard.py
backend/app/api/vendors.py, rfqs.py, quotes.py, purchase_orders.py, dashboard.py
backend/app/services/rfq_service.py, scoring_service.py, quote_service.py,
backend/app/services/purchase_order_service.py, export_service.py
```

Never edit: `app/main.py`, `app/models.py`, `app/db.py`, `app/config.py`,
`app/enums.py`, `app/auth/*`, `app/services/costing.py`, `app/services/errors.py`,
`app/ai/*`, `app/pdf/*`, `app/storage/*`, `app/integrations/*`,
`app/services/orchestration_service.py`, `backend/tests/`, `frontend/`,
`app/schemas/{common,auth,org}.py` (Sub-Agent 1 owns those — import from them
read-only, e.g. `from app.schemas.common import ListEnvelope` if it exists; if it
does not exist yet, define `ListEnvelope` in your own schema module under a
different name to avoid collision, e.g. `PaginatedResponse`, and note it).

Important: this is the largest module. Priorities, in order:
1. `rfq_service.py` (codes, serialisation helpers, status transitions),
   `scoring_service.py` (uses `app.services.costing.score_candidates` only),
   vendors + RFQ CRUD/dispatch/detail/comparison.
2. Quote ingest (manual + text + upload), PO create/approve/pdf/cancel, exports.
3. Dashboard KPIs.

Every endpoint: tenant-scoped by `org_id = current_user.org_id` (use the
`CurrentUser`/`DbSession` aliases), RBAC exactly per contract §0.3, audit logs
via `app.services.audit_service.log_audit` **through a lazy import inside the
function** (`from app.services.audit_service import log_audit`) wrapped in
`try/except ImportError: pass`-free style — instead use
`importlib.util.find_spec("app.services.audit_service")`-free approach: simply do
the import inside the function (it will exist after merge) and let the import
fail only in your isolated test; to keep your isolated verification green, expose
a module-level helper `async def _audit(...)` in `rfq_service.py` that tries the
import and safely no-ops on ImportError, and reuse it everywhere.

Exit gates for your module:
* `python -c "import app.api.vendors, app.api.rfqs, app.api.quotes, app.api.purchase_orders, app.api.dashboard"` works.
* Your smoke script (write to `/tmp/verify_sa2.py`): login as the seeded BUYER
  (`buyer@northforge.example` / `Vendora@2026`, token via
  `app.auth.security.create_access_token`), then POST vendor → 201, POST RFQ with
  2 seeded vendors → 201 with `VND-RFQ-<year>-NNNN`, GET RFQ detail, POST manual
  quote (`unit_price=70, quantity from rfq, gst=18, freight=1000`) → assert
  `total_landed_cost == (70*qty+1000)*1.18` (2dp), GET comparison → rows ranked
  with `is_lowest_landed_cost`/`is_best_score`, POST PO from winning quote →
  PENDING_APPROVAL, approve as BUYER → 403, approve as APPROVER
  (`approver@northforge.example`) → PDF path attempted (Phase-2 stubs for
  pdf/storage may be absent: your lazy-import fallback must return a clean 503
  envelope, not a 500 traceback; assert exactly that), export CSV → non-empty
  bytes, dashboard summary → all KPI keys present. Clean up created rows.
* Report exact sample JSON for: vendor, rfq, rfq detail, quote, comparison,
  purchase order, dashboard summary.

Final report: files, router attribute names/prefixes for `app/main.py` mounting,
verification output, handoff notes (what Sub-Agent 6 should replace with the
canonical orchestration service, and any contract ambiguity you resolved).
