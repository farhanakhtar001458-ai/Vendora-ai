# Sub-Agent 3 — AI Quote Parser & Negotiation Draft Engine

You are building one module of **Vendora**, a production multi-tenant B2B procurement SaaS.
Project root: `/home/user/Vendora-ai/vendora`. Backend: `backend/`, venv python:
`/home/user/Vendora-ai/vendora/.venv/bin/python`.

**Read first (mandatory):**
1. `vendora/docs/SUBAGENT_BRIEF.md` — global rules + foundation inventory.
2. `vendora/docs/api_contract.md` — LOCKED API surface (§1 `Anomaly`/`Quote`, §3 `app.ai` interfaces).
3. `vendora/docs/phase2_brief.md` — **your section: "Sub-Agent 3"** plus Addendum A.
4. `vendora/backend/app/models.py` (`Rfq`, `Quote`, `Vendor`),
   `app/services/costing.py`, `app/config.py`, `app/enums.py`.

Build exactly what Sub-Agent 3's section specifies, inside
`backend/app/ai/` only:

```
backend/app/ai/__init__.py      (public re-exports; must stay import-safe)
backend/app/ai/llm_client.py
backend/app/ai/quote_parser.py
backend/app/ai/mock_payloads.py
backend/app/ai/negotiation_agent.py
backend/app/ai/prompts.py       (optional split of prompt templates)
```

Never edit anything outside `backend/app/ai/`. In particular do not touch
`app/services/costing.py`, `app/api/*`, `app/integrations/*`, `backend/tests/`,
`frontend/`.

Dependencies available: `httpx`, `pypdf`, `openpyxl`, `reportlab`, `pydantic`,
`python-dateutil`-free (do not rely on it). Python 3.11 interpreter, 3.12 syntax
allowed (no 3.12-only stdlib features).

Hard requirements:
* `MOCK_AI=true` (the dev default) → zero network calls, deterministic output.
  The whole pipeline must be demoable offline in under 2 minutes.
* `parse_quote` must never raise on messy vendor text; it degrades to
  `confidence_score` < 0.5, `None` fields and `MISSING_FIELD` anomalies.
* Real provider mode (`MOCK_AI=false` + `GEMINI_API_KEY` or `OPENAI_API_KEY`):
  strict JSON schema enforcement, timeout + exponential backoff with jitter,
  retries only on 429/5xx/timeout, and a typed `LLMError`.
* Deterministic `confidence_score` from objective signals (never
  `random()`): fraction of required fields present, source type weight
  (structured XLSX/CSV > PDF text > raw text > image), regex-vs-LLM agreement on
  unit price, and anomaly penalties. Document the formula in a docstring.
* `negotiation_agent.draft_counter_offer` must never leak competitor identities:
  run a `redact_competitor_names` pass even in mock mode, and add a docstring
  stating the guarantee. Support `Tone.ENGLISH` and `Tone.HINGLISH`
  (natural, respectful Hinglish — not caricature), target price ≤ current unit
  price and ≥ 3% below it when possible, and a concrete deadline/credit ask.
* `mock_payloads.py` needs 6 realistic Indian B2B vendor replies, including
  messy WhatsApp text ("72.50/kg chalega, freight 1800, 18% GST, 15 din credit,
  delivery 7 din"), an Excel-style table block, and one with a deliberately
  missing GST so anomaly detection fires.

Verification (write scripts to `/tmp/…`, never inside the repo) and paste output:
1. `parse_quote` on: plain text; a reportlab-generated PDF with an embedded price
   table (extract with pypdf and assert unit price parsed); an openpyxl-generated
   XLSX quote sheet; the messiest WhatsApp mock (assert anomalies include
   `HIGH_FREIGHT` or `MISSING_GST`, and `confidence_score` between 0 and 1).
2. Prove mock mode makes no HTTP call (monkeypatch `httpx.AsyncClient.send` /
   `httpx.AsyncClient.request` to raise, then run the mock path).
3. `evaluate_anomalies` unit checks for all four danger/warning paths
   (`MISSING_GST`, `HIGH_FREIGHT`, `DELIVERY_PAST_DEADLINE`,
   `OVER_TARGET_BUDGET`) plus `LEAD_TIME_TIGHT`.
4. `draft_counter_offer` for both tones against a seeded RFQ/quote-shaped object
   (construct lightweight stand-ins if the DB is inconvenient; real
   `app.models.Rfq/Quote/Vendor` instances are preferred) — assert the other
   vendors' names never appear, a `₹` amount appears, subject < 90 chars, target
   price < current unit price.

Final report: files, exact exported signatures (must match contract §3),
sample parsed JSON, sample counter-offer bodies for both tones, verification
output, and handoff notes for Sub-Agent 4 (webhooks), Sub-Agent 6
(orchestration) and Sub-Agent 2 (upload endpoint).
