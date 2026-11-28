# Sub-Agent 4 — Storage (S3/R2), Messaging Dispatch, Webhooks, PO PDF Engine

You are building one module of **Vendora**, a production multi-tenant B2B procurement SaaS.
Project root: `/home/user/Vendora-ai/vendora`. Backend: `backend/`, venv python:
`/home/user/Vendora-ai/vendora/.venv/bin/python`.

**Read first (mandatory):**
1. `vendora/docs/SUBAGENT_BRIEF.md` — global rules + foundation inventory.
2. `vendora/docs/api_contract.md` — LOCKED API surface (§2.7, §2.9, §2.12, §3).
3. `vendora/docs/phase2_brief.md` — **your section: "Sub-Agent 4"** plus Addendum A.
4. `vendora/backend/app/models.py`, `app/config.py`, `app/utils.py`,
   `app/services/costing.py`, `app/enums.py`.

Build exactly what Sub-Agent 4's section specifies, inside these directories only:

```
backend/app/storage/__init__.py, storage_service.py, downlink.py
backend/app/integrations/__init__.py, email_client.py, whatsapp_client.py,
                              webhook_router.py, message_templates.py
backend/app/pdf/__init__.py, po_generator.py, inr_words.py
```

Never edit anything outside those directories (`app/main.py`, `app/api/*`,
`app/ai/*`, `app/services/*`, `backend/tests/`, `frontend/` are off-limits).

Dependencies: `boto3`, `reportlab`, `pypdf`, `httpx` are installed. No network in
this sandbox — so `MOCK_EXTERNAL=true` / `STORAGE_BACKEND=local` paths must be the
ones you test; S3 code paths must be import-safe and unit-checked by
monkeypatching boto3 (never dial the network).

Hard requirements:
* `storage_service`: strict MIME allowlist (PDF, XLSX, CSV, PNG, JPG/JPEG),
  magic-byte sniffing, ≤10 MB, sanitized filenames, tenant-namespaced keys
  `org/<org_id>/<prefix>/<yyyymm>/<uuid8>-<name>`, path-traversal protection both
  on key construction and on read (resolve + ensure inside the storage root).
  Local signed URLs: HMAC-SHA256 over `key|expires` with `settings.jwt_secret`,
  time-limited, verified in `downlink.router` (`GET /api/v1/files/{key:path}?expires=&sig=`)
  returning a `StreamingResponse` with `Content-Disposition: attachment`.
* `email_client` / `whatsapp_client`: dispatch RFQ notifications, counter-offers
  and final POs; Resend/SMTP for email, Meta Cloud API for WhatsApp; retries with
  backoff; `MOCK_EXTERNAL=true` → structured log + deterministic
  `MOCK-EMAIL-…`/`MOCK-WA-…` reference, no network. HTML email template must
  look like Vendora (navy `#0F172A`, blue `#2563EB`, 1px `#E2E8F0` dividers,
  tracking code in mono).
* `whatsapp_client.verify_webhook_signature(raw_body, header_value)` —
  `sha256=` + `hmac.new(secret, raw, sha256).hexdigest()` compared with
  `hmac.compare_digest`; tolerant of the header being absent only when
  `MOCK_EXTERNAL=true`.
* `webhook_router`: the four routes in contract §2.12, Meta verification
  handshake, native Meta payload parsing (`entry[].changes[].value.messages[].text.body`,
  `…[].from`, `…[].document`), canonical payload support, attachment base64
  decode → `upload_file`, RFQ matching by code then vendor by email / normalised
  WhatsApp number inside the org, and quote persistence via a lazy import of
  `app.services.orchestration_service.ingest_quote` with a correct self-contained
  fallback (writes the `Quote` with `app.services.costing.compute_landed_cost` and
  parses via `app.ai.quote_parser.parse_quote` when available). Never 500 on
  unmatched input; return `202 {"matched": false, "reason": …}`.
* `po_generator`: ReportLab A4 GST-compliant PO, deterministic, no external
  assets, ≤2 pages, contains PO number, buyer/vendor GSTIN, line item table,
  CGST/SGST split, credit terms, delivery date, approver name, and the subtle
  "Generated via Vendora" footer. `inr_words()` handles lakh/crore grouping.
  Signature: `async def generate_po_pdf(*, po, rfq, quote, vendor, organization,
  approver_name, output_dir=None) -> tuple[bytes, str]` (bytes, filename). Accept
  either ORM instances or plain stand-ins exposing the same attributes.

Verification (scripts in `/tmp`, never in the repo), paste output:
1. Upload → read → signed URL → `verify_local_url` OK; rejects `../` traversal
   key, 11 MB payload (`FILE_TOO_LARGE`), `.exe` (`UNSUPPORTED_FILE_TYPE`), empty
   file (`EMPTY_FILE`), and a PDF whose declared MIME is `image/png` (mismatch).
2. Webhook signature: valid Meta-shaped body passes, tampered body fails; mock
   mode passes without a header. `GET /webhooks/whatsapp` handshake echoes
   `hub.challenge` when the token matches, 403 otherwise (use a small temp
   FastAPI app with `httpx.ASGITransport`).
3. PO PDF: build ORM-like stand-ins from the seeded demo numbers; assert `%PDF`,
   `pypdf` page count ≥ 1, extracted text contains the PO number, buyer GSTIN,
   "CGST", and "Generated via Vendora"; also assert `inr_words(145000)` ==
   "One Lakh Forty Five Thousand Rupees Only" style output.
4. Email/WhatsApp mock dispatch: `SendResult(ok=True, mock=True)` and **no**
   network call (monkeypatch httpx).

Final report: files, exported signatures (must match contract §3 exactly),
router attribute names (`webhook_router.router`, `downlink.router`) for
`app/main.py` mounting, verification output, and handoff notes for Sub-Agent 2
(PO approval + quote upload call sites) and Sub-Agent 6 (orchestration/webhooks).
