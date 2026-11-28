# Vendora — 5-minute demo script

For a live walkthrough (screen share or in person). Times are deliberately generous;
the whole flow runs in well under two minutes once the vendors reply.

**Before the call**

```bash
docker compose up -d                      # or the two local processes
python scripts/seed.py --reset-demo       # clean demo org
python scripts/smoke_test.py              # 40 checks, proves the API is healthy
```

Open <http://localhost:3000>. Keep the API docs (<http://localhost:8000/docs>) in a second
tab for the "it really is a real API" moment.

---

## 0:00 — The problem (30 s)

> "A buyer sends one RFQ to eight vendors. The replies come back as a PDF, an Excel file, a
> WhatsApp text and a photo of a printout. Some quote per kg while the RFQ says tonnes, one
> forgets GST, one buries freight in the rate. Comparing them honestly takes an afternoon —
> so most teams just take the lowest *headline* price and lose money on freight and credit."

Show the **Dashboard**: active RFQs, quotes received, approval queue, savings trend.

## 0:45 — Dispatch (45 s)

Sign in as **BUYER** (one click on the login screen, password `Vendora@2026`).

**RFQs → New RFQ**:

* Title: `MS Angle 50x50x5mm — Q1 structural`
* Item: `MS Angle 50x50x5mm`, quantity `1200`, unit `KG`
* Specs: `IS 2062 E250A, mill test certificate, delivery to Bhopal plant`
* Target budget: `95000`
* Select 3 vendors, channels **Email + WhatsApp**, dispatch immediately

> "One form. Vendora renders the email and the WhatsApp template, sends both, and stamps
> each vendor's dispatch status. Same-origin, no vendor ever sees another vendor's address."

## 1:30 — Replies parse themselves (45 s)

On the RFQ page press **Simulate reply** → *Clean reply*, PDF attached → **Generate & ingest**.
Do it again with *Messy reply* (WhatsApp).

> "That went through the real ingestion pipeline: text extraction, field detection,
> anomaly rules, confidence scoring. A messy WhatsApp message becomes a structured quote
> with a confidence number — and the flags tell you what to double-check."

Point at the anomaly badges and the confidence percentages.

## 2:15 — The comparison is the product (60 s)

Scroll the **Comparison matrix**.

> "Landed cost — unit × quantity plus freight, then GST — is what actually leaves your bank
> account. Then we score 50 % cost, 25 % delivery, 15 % rating, 10 % credit. The lowest
> headline price is often not the winner, and now you can see exactly why."

Show **CSV** and **Excel** export. Mention the tie-break badges (Lowest / Best).

## 3:15 — Negotiation, with a human in the loop (45 s)

**Negotiation** card → tone **Hinglish** → **Draft**.

> "It targets the best *per-unit* benchmark, deepens the ask by 3–5 %, and never goes below
> 88 % of the quoted rate — it won't invent a fantasy number. Competitor names are redacted.
> Nothing is sent until I press send."

Press **Send**. Show the audit entry.

## 4:00 — Approval, not a rubber stamp (45 s)

**Award to …** the winning vendor → PO `PENDING_APPROVAL`.

Sign in as **APPROVER** → open the PO → **Approve** → tick the confirmation → **PDF**.

> "Above the org's limit the buyer literally cannot do this — the API answers 403
> `APPROVAL_ROLE_REQUIRED`. And approval needs an explicit confirmation, so nobody issues a
> binding order with a stray click. Here's the GST-compliant PO: both GSTINs, CGST/SGST,
> amount in words, approver's name."

## 4:45 — The audit trail (15 s)

Scroll the PO's **Audit trail**: created → approved → PDF generated, with actor, time and
metadata (including `threshold_escalation: true`).

> "Every step is attributable. That is what procurement compliance actually needs."

---

## Objection handling

| Question | Answer |
| --- | --- |
| "Does it send anything automatically?" | No. Counter-offers and POs both require an explicit human action; the API enforces it. |
| "What if the AI misreads a quote?" | Every field is stored with its parsed confidence and the raw text is kept next to it; you can correct it before awarding, and the flags surface the risky ones. |
| "Can two customers see each other's data?" | No — every row carries `org_id`, child tables use composite `(id, org_id)` foreign keys, and other tenants' ids return 404. It is covered by dedicated tests. |
| "Is this a prototype?" | 51 backend tests, a 40-check live smoke test, lint, typecheck and a production build gate the repo; the API refuses to boot in production with placeholder secrets. |
| "Can we use our own LLM/email/WhatsApp?" | Yes — Gemini or OpenAI, Resend or SMTP, Meta Cloud API. One env var each; mock mode is the default for demos. |

## Reset between demos

```bash
python scripts/seed.py --reset-demo
```

or press **Reset demo** in the API docs (`POST /api/v1/dev/reset-demo`) — development only.
