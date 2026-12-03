# Vendora AI — Voice Procurement & 3-Way Conference Calling

**Status (2026-12-03):** backend and the frontend "AI Voice Procurement" section are
implemented and tested on branch `arena/f8bd621b-vendora-ai`; production configuration
(provider account, secrets) and deployment are **not** done yet (see §8).
**Scope:** an AI voice agent that calls vendors, records a structured quotation, keeps the
vendor on a conference bridge, calls the buyer, and only connects the two after explicit
buyer approval.

> Nothing in this feature places an order, and nothing dials a real number until an
> administrator configures a telephony provider **and** a buyer explicitly starts a campaign.

---

## 1. Phase 1 — Repository inspection (what exists today)

| Layer | What is there | Reused by voice procurement |
| --- | --- | --- |
| Backend | FastAPI 0.115, SQLAlchemy 2.0 async, Alembic, Pydantic v2 (`vendora/backend`) | app factory, error envelope, middleware, services layout |
| Auth | JWT (HS256) + HttpOnly cookie, `get_current_user` / `get_current_org` / `require_roles` | every voice endpoint |
| Tenancy | every business table carries `org_id`; composite `(id, org_id)` FKs | every new voice table |
| Domain | `Organization`, `User`, `Vendor`, `Rfq`, `RfqVendor`, `Quote`, `NegotiationDraft`, `PurchaseOrder`, `AuditLog` | RFQ, vendor, user, quote and audit rows are reused, never duplicated |
| AI | `app.ai.llm_client.complete_json` (Gemini / OpenAI, `MOCK_AI` short-circuit, retries, strict JSON) | conversation turns, extraction, intent checks |
| Integrations | `email_client`, `whatsapp_client` (`normalise_phone`, HMAC webhook verification), `webhook_router` | phone normalisation, OTP delivery, webhook patterns |
| Background work | none (request-scoped only) | new DB-backed job queue + worker |
| Frontend | Next.js 15 App Router, Tailwind design tokens (`vnd-*`), `DataTable`, `primitives`, `api.ts` client | new **AI Voice Procurement** section |
| Deployment | Vercel (frontend, root `vendora/frontend`, proxying `/api/*` to Render) + Render Docker API; Postgres on Supabase (`vendora-ai`, `ap-south-1`), Alembic revision `0003_tenant_fk` | unchanged; additive migration `0004_voice_procurement` |

Production facts verified before coding: Vercel project `vendora-ai` (Next.js, production
branch `main`, `BACKEND_INTERNAL_URL=https://vendora-ai-api-prod.onrender.com`,
`NEXT_PUBLIC_DEMO_MODE=false`); Supabase project `vendora-ai` holds the live schema at
Alembic revision `0003_tenant_fk` with real RFQs, so the migration must be additive only.

## 2. Architecture

```
                     ┌──────────────────── FastAPI ────────────────────┐
 Provider webhooks ─▶│ voice_telephony.py  (signature verify, dedupe)  │
 TwiML / ExoML     ◀─│ voice_service.py     (state machine, consents)   │
 WebSocket media   ◀─▶│ voice.stream.py      (AgentStream / Media Stream)│
 REST API          ◀─▶│ voice_procurement.py (campaigns, calls, quotes)  │
                     │ voice_jobs.py        (DB queue + worker loop)   │
                     └──────────────┬──────────────────────────────────┘
                                    │
        ┌───────────────────────────┼─────────────────────────────┐
        ▼                           ▼                             ▼
 app/voice/conversation.py   app/voice/extraction.py      app/voice/comparison.py
 (turn-based state machine)  (regex + LLM extraction)     (transparent scoring)
        │                           │                             │
        └──────────────► app/voice/telephony/*  ◀─────────────────┘
                    mock │        twilio │        exotel
```

* **The AI engine never imports a provider.** `ConversationManager` consumes text turns and
  emits `AgentTurn` instructions; `TelephonyProvider` adapters turn those instructions into
  TwiML, ExoML leg actions, or media-stream audio.
* **Turn-based core, two speech transports.** `VOICE_SPEECH_MODE=provider` lets the
  telephony provider do speech recognition and TTS (Twilio `<Gather input="speech">` +
  `<Say>`). `VOICE_SPEECH_MODE=media_stream` streams audio over a WebSocket and runs our own
  STT/TTS (required for Exotel, which has no built-in STT).
* **The vendor is never dropped to call the buyer.** The vendor leg is moved into a
  conference bridge and held there; the buyer is dialled on a second leg and joins the *same*
  bridge only after approval.

## 3. Database changes (migration `0004_voice_procurement`)

Additive only. Existing tables keep their data.

| Table | Purpose |
| --- | --- |
| `voice_campaigns` | one RFQ → one calling campaign (status, language, buyer, limits, selection, idempotency key) |
| `voice_calls` | one vendor engagement: vendor leg + buyer leg + conference, status machine, outcome, hold deadlines |
| `voice_conferences` | bridge record (`provider_conference_id`, hold deadline, AI enabled/muted) |
| `voice_participants` | AI agent / vendor / buyer legs with connection status |
| `vendor_quotations` | structured quotation with **nullable** commercial fields, claims, "not provided" list |
| `voice_transcripts` | per-utterance transcript (speaker, language, confidence) |
| `voice_consents` | AI disclosure, recording, conference-join and opt-in consents with evidence |
| `voice_negotiation_events` | price/term changes proposed or agreed during the conference |
| `voice_webhook_events` | provider webhook idempotency + audit |
| `voice_jobs` | durable background jobs (start call, call buyer, hold timeout, retries, polling) |
| `voice_phone_verifications` | buyer phone OTP verification |

Columns added to existing tables (all nullable / defaulted):

* `users.phone` (encrypted), `users.phone_masked`, `users.phone_verified_at`
* `vendors.phone` (encrypted), `vendors.phone_masked`, `vendors.voice_consent`,
  `vendors.voice_consent_at`, `vendors.voice_consent_source`, `vendors.min_order_quantity`,
  `vendors.availability_status`
* `rfqs.target_unit_price`, `rfqs.requirements_json`
* `quotes.source_channel` can now be `VOICE` (VARCHAR enum, no type change)

Phone numbers are encrypted at rest with Fernet (`VOICE_ENCRYPTION_KEY`) and only ever
returned masked. Foreign keys are composite `(id, org_id)` where the parent supports it, so
cross-tenant linkage stays impossible at the database level.

## 4. API surface

All under `/api/v1/voice-procurement` (authenticated, tenant-scoped, RBAC: ADMIN/BUYER act,
APPROVER reads).

```
POST   /campaigns                              create (Idempotency-Key supported)
GET    /campaigns                              list
GET    /campaigns/{id}                         detail (calls, quotations, conference)
POST   /campaigns/{id}/start                   {confirm:true} — explicit authorisation to dial
POST   /campaigns/{id}/pause | /resume | /cancel
GET    /campaigns/{id}/vendors                 discovery preview with scores + reasons
GET    /rfqs/{id}/vendors                      same discovery for the RFQ
GET    /calls  ·  GET /calls/{id}
POST   /calls/{id}/pause | /resume
GET    /calls/{id}/transcript
GET    /calls/{id}/quotation
POST   /calls/{id}/buyer-approval              dashboard approval / decline
POST   /calls/{id}/negotiations                record a negotiated change
POST   /calls/{id}/retry                       manual retry of a failed / no-answer call
POST   /calls/{id}/simulate                    mock-provider simulation (non-production)
GET    /conferences/{id}  ·  POST /conferences/{id}/end  ·  /ai  ·  /speak
GET    /rfqs/{id}/quotations  ·  /comparison  ·  /summary
POST   /quotations/{id}/verify                 mark fields verified against evidence
POST   /admin/purge                            retention purge (ADMIN)
GET    /dashboard                              KPI cards (real rows only)
POST   /buyer-phone/request-verification | /buyer-phone/verify
GET    /config                                 provider readiness + limits (no secrets)
POST   /webhooks/{provider}                    public, signature-verified, idempotent
GET|POST /telephony/twilio/...                 signed TwiML endpoints (voice, gather, exit, announce)
WS     /media-stream/{provider}                AgentStream / Twilio Media Streams
```

Vendor voice data lives on the existing vendor directory: `POST`/`PATCH /api/v1/vendors`
accept `phone`, `voice_consent`, `min_order_quantity` and `availability_status`; the number
is normalised to E.164, encrypted at rest and only ever returned as `phone_masked`.
Omitting `phone` on an update keeps the number on file, `phone: null` clears it, and
`voice_consent` records (or withdraws) the timestamped permission to be called.

## 5. Provider requirements (verified 2026-12-03)

| Requirement | Exotel | Twilio |
| --- | --- | --- |
| India outbound | Yes — ExoPhone caller ID on licensed Indian networks, Mumbai API cluster | Yes, **only from a non-Indian number**; consent mandatory, UCC enforcement |
| Business eligibility | KYC + ExoPhone + API key/token/SID | Account SID + auth token + voice number |
| Conference | Bridges API (`POST /bridges`, `JoinBridge`/`LeaveBridge`) | `<Conference>` + Participants API |
| Hold | `<Hold>` / `<UnHold>` leg actions with music-on-hold | Participant `Hold=true` + `HoldUrl` |
| Outbound API | `POST /v2/accounts/{sid}/legs` (ExoML) | `POST /2010-04-01/Accounts/{sid}/Calls.json` |
| Webhooks | v1 HTTP status callbacks; **ExoML legs deliver events over gRPC** (`leg_event_endpoint`, mandatory) — REST polling exists but the gRPC receiver is not implemented here | HTTP webhooks, `X-Twilio-Signature` HMAC-SHA1 |
| Speech | No built-in STT; AgentStream bidirectional WebSocket (PCM16, 8/16/24 kHz) + our STT/TTS | `<Gather input="speech">` (turn-based) or Media Streams (μ-law) |
| Pricing | Usage-based, 60-second pulses, rates quoted per bill plan; 18% GST | Public per-minute rates (≈ $0.0496/min to Indian mobile) |

**Selection.** Exotel is the better fit for Indian vendors (in-country caller ID, DLT/A2P
declaration with an Indian originating access provider) but its ExoML leg API requires a gRPC
event endpoint whose `.proto` is not public, so the Exotel adapter is complete on the
documented REST + AgentStream surface and **refuses to dial** until `EXOTEL_LEG_EVENT_ENDPOINT`
is configured and validated with Exotel. Twilio is the reference implementation that can run
the mandatory workflow end to end today; its limitation is the international caller ID.

**Indian telecom rules that shaped the design** (TRAI TCCCPR Third Amendment, notified
18 Sep 2026): application-initiated / AI voice calls are "A2P calls" that must be declared in
advance to the originating access provider with the CLI ranges used, otherwise they are
treated as unsolicited commercial communication; service calls that complete an ongoing
transaction need explicit, revocable consent; enquiry-based calls have a seven-day window;
A2P calls from 140xx/1600xx/1601xx series are exempt from the ₹0.05/min termination charge.
The product therefore records timestamped consent evidence per call, requires a vendor
opt-in flag before dialling, enforces a configurable calling window, and never bulk-dials.

Sources: Exotel developer docs (ExoML legs/bridges/actions, AgentStream WebSocket protocol,
Connect API, voice FAQs), Twilio India voice guidelines, TRAI TCCCPR reporting
(exotel.com, developer.exotel.com, docs.exotel.com, twilio.com/en-us/guidelines/in/voice,
thetelephony.co, zeebiz.com).

## 6. Environment variables

`vendora/.env.example` lists every variable with placeholders. Only the selected provider's
credentials are required. The production gate refuses to boot when `VOICE_PROVIDER` is not
`mock` and the matching credentials, `VOICE_WEBHOOK_SECRET`, `VOICE_TOKEN_SECRET` or
`VOICE_ENCRYPTION_KEY` are missing.

## 7. Deployment risks

1. **Migration on the live Supabase database** — additive only (new tables + nullable
   columns); tested from `0003_tenant_fk` upward. Run `alembic upgrade head` before the new
   API image serves traffic.
2. **Production boot gate** — new required variables apply only when a real provider is
   selected, so an unconfigured deploy keeps booting exactly as before (voice stays in mock
   and cannot dial).
3. **Multiple API workers** — call control is stateless between webhooks; durable jobs and
   webhook idempotency live in Postgres, so `WEB_CONCURRENCY=2` is safe.
4. **Webhook reachability** — provider callbacks must reach the API directly
   (`APP_BASE_URL`); the Vercel rewrite does not proxy WebSockets, so media-stream URLs use
   the backend origin.
5. **Real calls** — the mock provider is rejected in production; simulated calls are flagged
   `is_simulated` and never create rows in `quotes`.

## 8. Implementation status

| Area | State | How it was checked |
| --- | --- | --- |
| Models, enums, crypto, config | done | `alembic upgrade` → `downgrade` → `upgrade`, `alembic check` clean |
| Migration `0004_voice_procurement` | done | applied on SQLite from `0003_tenant_fk`; production not migrated yet |
| Telephony adapters (mock / Twilio / Exotel) | done | unit tests; no live provider sandbox call has been made |
| Conversation, extraction, comparison, speech | done | unit tests, including "do not connect" = decline |
| Service layer, job queue, REST + telephony routers | done | integration tests on the mock provider |
| Voice test suite | done | `tests/test_voice_engine.py`, `tests/test_voice_procurement.py`; full suite green |
| Vendor voice fields on `/vendors` (encrypted phone, consent, MOQ, availability) | done | API test `test_vendor_voice_fields_are_editable_and_masked`; ciphertext checked in the stored column |
| Frontend "AI Voice Procurement" section | done | `tsc --noEmit`, `next lint`, `next build` clean; four pages rendered and driven in jsdom against mocked API responses; full campaign flow (create → start → simulate → quotation → comparison → summary → dashboard) run against the local API |
| Production secrets / provider account / DLT declaration | **not started** | — |
| Deployment (Supabase migration, Render, Vercel) | **not started** | — |

Known gaps that need a provider account or a product decision, not code:

* Exotel ExoML legs need a gRPC `leg_event_endpoint`; Exotel has not published the `.proto`.
  Until then the Exotel adapter polls `GET /legs/{LegSID}/external_events` and refuses to dial
  when the endpoint is unset.
* Twilio cannot place outbound calls to Indian numbers from an Indian caller ID; a
  non-Indian number is required.
* Real-call behaviour (TwiML / ExoML markup, speech latency, hold music) has only been
  exercised against the in-memory mock provider.
