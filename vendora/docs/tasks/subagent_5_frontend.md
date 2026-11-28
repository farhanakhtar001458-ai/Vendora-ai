# Sub-Agent 5 — Next.js 15 Vendora SaaS UI

You are building the **entire production frontend** of Vendora, a multi-tenant B2B
procurement SaaS. Project root: `/home/user/Vendora-ai/vendora`, frontend at
`frontend/` (Next.js 15 App Router, TypeScript strict, Tailwind 3.4, React 19).

**Read first (mandatory):**
1. `vendora/docs/SUBAGENT_BRIEF.md` — global rules + foundation inventory.
2. `vendora/docs/api_contract.md` — LOCKED API surface (especially §1 schemas and §4 frontend notes).
3. `vendora/docs/phase2_brief.md` — **your section: "Sub-Agent 5"** plus Addendum A.
4. `frontend/src/types/api.ts`, `frontend/src/lib/api.ts`,
   `frontend/src/lib/{cn,format,constants}.ts`, `frontend/src/app/globals.css`,
   `frontend/tailwind.config.ts` — these are already provided. Use them.

You own all of `frontend/src/` **except**: `lib/api.ts`, `types/api.ts`,
`app/globals.css`, `tailwind.config.ts`, `app/layout.tsx` (do not edit these;
report if truly blocking). You may add files anywhere under `src/app/`,
`src/components/`, `src/lib/` (new files only, e.g. `useSession.ts`,
`toast.tsx`), `src/hooks/`.

## Design system (mandatory, from the product spec — Section 3)
Light-first enterprise SaaS (Stripe / Linear / Ramp): generous whitespace, crisp
`1px #E2E8F0` borders, **no** heavy shadows, **no** gradients.
Palette tokens (use the Tailwind names, never raw hex in components):
`canvas #F8FAFC`, `surface #FFFFFF`, `border #E2E8F0`, `brand #0F172A`,
`accent #2563EB`, `success #059669` on `#ECFDF5`, `warning #D97706` on
`#FFFBEB`, `danger #DC2626` on `#FEF2F2`, text `ink #0F172A`,
`ink-secondary #475569`, `ink-muted #94A3B8`.
Typography: Inter (self-hosted, already in layout) for UI; **all currency, GST %,
AI scores and tracking codes** use `font-mono tabular-nums` (`vnd-num` class), and
numeric table columns are right-aligned. Type scale: page title 24/600
tracking-tight (`vnd-page-title`), card title 16/600 (`vnd-card-title`), body
14/24, table headers & pills 12px uppercase tracking-wider `#475569`
(`vnd-label`, `vnd-pill-*`). Geometry: `p-6` canvas, `p-5` cards, `rounded-card`
(12px) cards, `rounded-control` (8px) buttons/inputs, fixed 240px white sidebar
with a 1px right border (`w-sidebar`, `vnd-nav-item`/`vnd-nav-item-active`).
Interactions: right-aligned slide-over drawers (not cramped modals) for the
counter-offer review and quote details; skeleton loaders (`vnd-skeleton`), never
spinners; empty states with a single primary CTA; toast notifications; error
banners with retry. Microcopy is short and action-oriented ("Create RFQ",
"₹42,500 saved vs. highest quote", "Review AI Counter-Offer").

## Screens (all must exist and be fully interactive)
1. `/` → redirect (`/dashboard` when a session exists, else `/login`).
2. `(auth)/login`, `(auth)/register` — split-screen brand panel + form card.
   On success `storeSession(session)` then `router.push('/dashboard')`.
   Show inline field errors from `ApiError.fields`, a top form error banner from
   `ApiError.message`. Register also asks approval threshold and currency.
3. `(app)/layout.tsx` — the SaaS shell described above, client-side session
   guard (`useSession`), role-aware nav/CTAs, sign-out. Must be responsive:
   sidebar collapses to a 64px icon rail on tablet, becomes an overlay on mobile
   with a hamburger in the top bar.
4. `/dashboard` — KPI cards (Active RFQs, Quotes Received, Avg. Savings %,
   Pending Approvals), savings summary with a lightweight SVG chart of
   `savings_series`, recent RFQs table, pending-approval queue (Approve button
   only for APPROVER/ADMIN), skeletons + empty states.
5. `/rfqs` — searchable, status-filtered RFQ table (mono code, item, qty, deadline
   with a warning pill when ≤3 days, vendors, quotes, lowest landed cost,
   status pill), "Create RFQ" CTA, empty state.
6. `/rfqs/new` — 3-step wizard (Details → Vendors & channels → Review) with
   validation, quantity/unit, target budget, deadline (date input, min today),
   specs textarea, vendor multi-select (from `api.listVendors`), channel toggle
   Email/WhatsApp/Both, dispatch-now switch, Review + submit.
7. `/rfqs/[id]` — the centrepiece (see below).
8. `/vendors` — TanStack Table v8 directory with sorting, search, category filter,
   rating badge, add/edit modal (validated form), archive confirm, skeletons.
9. `/purchase-orders` — PO table (mono PO number, RFQ code, vendor, total, status,
   approved by/at), status filter, CSV/XLSX export, PDF download (blob → object
   URL), empty state. `/purchase-orders/[id]` — PO detail, approval timeline,
   role-gated Approve (with `confirm` dialog) / Cancel, PDF download.
10. `/settings` — org profile form (name, GSTIN, address, currency, approval
    threshold), team table + invite modal (role select, surfaces the generated
    `temporary_password` once), deactivate, role permission matrix, audit trail
    table with filters and pagination.

### RFQ detail specifics
* Header: `rfq_code` (mono), title, status pill, deadline countdown, target budget,
  dispatched vendors with channel badges and dispatch status.
* **Comparison matrix** from `api.comparison(id)`: rows sorted by rank; columns
  Vendor (with rating), Unit price, Freight, GST %, **Landed cost**, Credit days,
  Delivery days, AI score (number + thin progress bar), Confidence, Anomalies.
  Lowest landed cost row gets a `success` badge ("Lowest Landed Cost");
  best AI score gets an `accent` badge ("Best AI Score"); anomaly badges in
  `danger`/`warning` with a tooltip/message. Savings callout above the table
  ("₹42,500 saved vs. highest quote" using `potential_savings`).
* Actions: Export (CSV/XLSX dropdown), Upload quote (modal: vendor select, file
  drag/drop with MIME + 10 MB client validation, or "Paste text" tab →
  `api.ingestTextQuote`), **Draft counter-offers** → right slide-over drawer
  (English/Hinglish toggle, per-vendor editable subject/body, target price,
  "Send counter-offer" with explicit confirmation step), **Approve & Generate PO**
  (choose winning quote → `api.createPurchaseOrder` then `api.approvePurchaseOrder`;
  BUYER sees the button disabled with an explanatory tooltip; 403 surfaces a
  clean banner), and a dev-only **Simulate vendor reply** button
  (`process.env.NODE_ENV !== 'production'`) that picks the next RFQ vendor without
  a quote and refreshes.
* Quote list with parse status, confidence pill and anomaly count; quote detail
  drawer with raw text and file download link.

## Engineering constraints
* Client components must not call absolute hosts — use `api.*` (relative URLs,
  proxied by `next.config.mjs`).
* No new npm dependencies. Icons: `lucide-react`. Tables: `@tanstack/react-table`
  where sorting/filtering is expected. State: React hooks + context only.
* Every page must render safely with the backend down (skeletons then an error
  banner with Retry), never a white screen or thrown error.
* Accessibility: `aria-label`s on icon buttons, focus-visible rings from
  `globals.css`, Escape closes modals/drawers, form labels bound to inputs,
  `role="dialog"` + `aria-modal`, keyboard-navigable tables/menus.
* Currency via `formatMoney(value, org.currency)`; dates via `formatDate` /
  `formatDateTime`; never `toLocaleString()` inline.
* No `any` in exported component props; prefer the contract types. Keep files
  under ~400 lines by splitting components.

## Verification (mandatory, paste output)
```
cd /home/user/Vendora-ai/vendora/frontend
npx tsc --noEmit          # must be clean
npx next build            # must succeed, list every route
```
Also `grep -rn "TODO\|FIXME\|placeholder-component" src` must return nothing.

Final report: route tree, component inventory, design-system compliance notes
(what you did for the matrix badges, drawer, skeletons, empty states,
responsiveness), build/typecheck output, and anything Sub-Agent 7 should wire to
live data or polish.
