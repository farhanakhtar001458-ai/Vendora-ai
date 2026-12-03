# Vendora deployment guide

Three supported paths, in increasing order of control:

1. **Vercel (frontend) + Render/Railway (API + Postgres + Redis)** — fastest, no servers.
2. **Single VPS with Docker Compose** — one machine, Caddy for TLS, everything self-hosted.
3. **Existing Kubernetes / PaaS of your choice** — build the two images, point at managed
   Postgres 16 + Redis 7, run `alembic upgrade head` as a release step.

The API refuses to boot in `ENV=production` unless the security gate passes (see
`docs/security.md` §7). That is intentional: a misconfigured deploy fails in the build
log, not silently in production.

---

## 0. Before you deploy

Generate the secrets once and keep them in your secret manager:

```bash
openssl rand -hex 48   # JWT_SECRET
openssl rand -hex 32   # WHATSAPP_WEBHOOK_SECRET
openssl rand -hex 32   # INBOUND_EMAIL_SECRET
openssl rand -hex 24   # POSTGRES_PASSWORD / REDIS_PASSWORD
```

You also need, for a fully live deployment:

| Provider | What | Where |
| --- | --- | --- |
| LLM | Gemini or OpenAI API key (`MOCK_AI=false`) | `GEMINI_API_KEY` / `OPENAI_API_KEY` |
| Email | Resend API key **or** SMTP host/user/password | `RESEND_API_KEY` / `SMTP_*` |
| WhatsApp | Meta Cloud API token + phone number id | `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID` |
| Storage | S3-compatible bucket (R2, S3, Spaces, MinIO) | `S3_*` |
| Domain | `app.yourdomain.com` (web) and `api.yourdomain.com` (API) | DNS |

> Demo mode (`MOCK_AI=true`, `MOCK_EXTERNAL=true`, `STORAGE_BACKEND=local`) is the default
> and is what you run locally. It is **not** deployable to production by design.

---

## 1. Vercel + Render (recommended for a first deployment)

### 1.1 API on Render

1. **New → Blueprint** is not required; create each resource manually:
   * **PostgreSQL 16** — note the *internal* connection string.
   * **Redis 7** (Key Value) — note the internal URL.
   * **Web Service** → this repo, root `vendora/`, **Dockerfile** `backend/Dockerfile`.
2. Health check path: `/health`. Start command comes from the image
   (`uvicorn app.main:app --host 0.0.0.0 --port $PORT`); set `PORT` if your plan injects it.
3. Environment variables:

```env
ENV=production
DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@INTERNAL-HOST:5432/vendora
REDIS_URL=redis://default:PASSWORD@INTERNAL-HOST:6379/0
JWT_SECRET=<48-byte hex>
APP_BASE_URL=https://api.yourdomain.com
FRONTEND_URL=https://app.yourdomain.com
CORS_ORIGINS=https://app.yourdomain.com
MOCK_AI=false
MOCK_EXTERNAL=false
GEMINI_API_KEY=<key>
RESEND_API_KEY=<key>
EMAIL_FROM=Vendora Procurement <rfq@yourdomain.com>
STORAGE_BACKEND=s3
S3_BUCKET=vendora-prod
S3_ENDPOINT_URL=https://<account>.r2.cloudflarestorage.com
S3_ACCESS_KEY=<key>
S3_SECRET_KEY=<key>
S3_REGION=auto
WHATSAPP_ACCESS_TOKEN=<token>
WHATSAPP_PHONE_NUMBER_ID=<id>
WHATSAPP_VERIFY_TOKEN=<random>
WHATSAPP_WEBHOOK_SECRET=<32-byte hex>
INBOUND_EMAIL_SECRET=<32-byte hex>
RUN_MIGRATIONS=true
SEED_ON_START=false
```

4. Migrations run from `backend/entrypoint.sh` when `RUN_MIGRATIONS=true`; keep
   `SEED_ON_START=false` in production. Create your first admin with the **Register**
   screen instead (it creates an organisation + ADMIN atomically).
5. Attach the custom domain `api.yourdomain.com` and enable TLS (Render does this
   automatically).

### 1.2 Web app on Vercel

1. **Add New → Project** → this repo, **Root Directory** `vendora/frontend`.
2. Framework preset **Next.js**; build `npm run build`; output is standalone.
3. Environment variables (Production):

```env
BACKEND_INTERNAL_URL=https://api.yourdomain.com
NEXT_PUBLIC_DEMO_MODE=false
```

`BACKEND_INTERNAL_URL` is read by `next.config.mjs` rewrites: the browser calls
`https://app.yourdomain.com/api/v1/...` and Next proxies to the API server-side. This means
**you do not need CORS at all for the web app** — but keep `CORS_ORIGINS` correct in case
you add a mobile client.

`NEXT_PUBLIC_DEMO_MODE=false` removes the *Simulate vendor reply* control from the UI. The
API also 404s the underlying endpoint in production, so both layers agree.

4. Deploy, then set the API's `FRONTEND_URL` to the Vercel domain if it changed.

### 1.3 Railway (alternative to Render)

Same variables; Railway gives you `DATABASE_URL`/`REDIS_URL` automatically — rewrite the
scheme to `postgresql+asyncpg://`. Deploy `backend/Dockerfile`, health check `/health`.

---

## 2. Single VPS (Docker Compose + Caddy)

Tested layout: 2 vCPU / 4 GB, Ubuntu 24.04, Docker 27.

```bash
# 1. DNS: A records for app.yourdomain.com and api.yourdomain.com -> server IP
git clone <repo> /opt/vendora && cd /opt/vendora/vendora

# 2. Configure
cp .env.example .env
$EDITOR .env     # paste SECTION 2 values; ENV=production; POSTGRES_PASSWORD; REDIS_PASSWORD
                 # add: PUBLIC_APP_URL=https://app.yourdomain.com
                 #      PUBLIC_API_URL=https://api.yourdomain.com

# 3. TLS reverse proxy config
$EDITOR infra/Caddyfile     # replace example.com with your domains

# 4. Launch (db, redis, api, web, caddy)
docker compose -f docker-compose.prod.yml --profile tls up -d --build

# 5. Verify
curl -fsS https://api.yourdomain.com/health
docker compose -f docker-compose.prod.yml logs -f backend
```

Operational notes:

* **Migrations** run on container start (advisory-locked, so restarts are safe).
* **Backups**: `docker compose -f docker-compose.prod.yml exec db pg_dump -U vendora vendora | gzip > backup-$(date +%F).sql.gz` — put it in cron and copy off-box.
* **Upgrades**: `git pull && docker compose -f docker-compose.prod.yml up -d --build`.
* **Logs** are JSON on stdout; ship them with Vector/Loki/CloudWatch as you prefer.
* **Scaling**: the API is stateless. Run `backend` with `--scale backend=3` behind Caddy
  (`reverse_proxy backend:8000` uses Docker DNS round-robin). Redis holds rate-limit
  counters, Postgres holds everything else.

---

## 3. Any other platform (Kubernetes, ECS, Fly.io)

Build two images:

```bash
docker build -f backend/Dockerfile  -t registry/vendora-api:1.0.0 .
docker build -f frontend/Dockerfile -t registry/vendora-web:1.0.0 ./frontend
```

Contract to satisfy:

| Requirement | Value |
| --- | --- |
| API port | `8000`, health `GET /health` (liveness) and `GET /ready` (DB + Redis) |
| Web port | `3000`, health `GET /` |
| Migrations | one-off job: `alembic upgrade head` (or `RUN_MIGRATIONS=true` on the API) |
| Filesystem | API is read-only except `LOCAL_STORAGE_DIR`; with `STORAGE_BACKEND=s3` nothing is written locally |
| Web env | `BACKEND_INTERNAL_URL` must reach the API over the cluster network |
| Secrets | injected as env vars; never baked into images |

---

## 4. Go-live checklist

Copy this into the release PR. Every line must be ticked.

**Configuration**
- [ ] `ENV=production` and the API boots (the gate rejects placeholder secrets)
- [ ] `JWT_SECRET` ≥ 32 random bytes, stored in a secret manager
- [ ] `CORS_ORIGINS` lists exactly the web origin (no `*`)
- [ ] `FRONTEND_URL` and `APP_BASE_URL` are https and match DNS
- [ ] `MOCK_AI=false`, `MOCK_EXTERNAL=false`, `STORAGE_BACKEND=s3`
- [ ] Webhook secrets are random (not `dev-*`) and `WHATSAPP_VERIFY_TOKEN` is set

**Data**
- [ ] `alembic upgrade head` applied; `alembic current` matches the head revision
- [ ] `SEED_ON_START=false`; demo data absent
- [ ] Automated `pg_dump` backup verified by restoring into a scratch database
- [ ] Postgres and Redis are not reachable from the public internet

**Integrations**
- [ ] A real RFQ email arrives (Resend/SMTP) with the PDF attachment
- [ ] A WhatsApp template message is delivered and the webhook returns `200`
- [ ] An inbound email webhook with a **wrong** secret returns `401`
- [ ] A Meta webhook with an invalid `X-Hub-Signature-256` returns `401`
- [ ] LLM parsing works with `MOCK_AI=false` (upload a real vendor PDF)
- [ ] Counter-offer drafts are generated, and the *send* button is the only way out
- [ ] A purchase order above the org threshold requires an APPROVER and produces a PDF

**Web app**
- [ ] `npm run build` green; `NEXT_PUBLIC_DEMO_MODE=false` (no simulator in the UI)
- [ ] Login, dashboard, RFQ detail, PO approval all work against the production API
- [ ] Security headers present: `curl -I https://api.yourdomain.com/health`
- [ ] No console errors; skeletons render on slow networks

**Operations**
- [ ] Uptime check on `/health` and `/ready`
- [ ] Log drain configured; alerts on 5xx rate and on `production_config_error`
- [ ] Rate limits verified (`429` after the configured burst)
- [ ] Rollback rehearsed: previous image tag + `alembic downgrade -1` where applicable
- [ ] `npm audit --omit=dev` and `pip-audit` reviewed; no high/critical

---

## 5. Post-deploy smoke test (5 minutes)

```bash
API=https://api.yourdomain.com

curl -fsS $API/health
curl -fsS $API/ready

TOKEN=$(curl -fsS -X POST $API/api/v1/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"org_name":"Smoke Co","full_name":"Smoke Admin","email":"smoke@yourdomain.com","password":"<strong-password>"}' \
  | python -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')

curl -fsS $API/api/v1/auth/me -H "Authorization: Bearer $TOKEN"
curl -fsS -o /dev/null -w '%{http_code}\n' $API/api/v1/rfqs -H "Authorization: Bearer $TOKEN"

# the simulator must be gone in production
curl -s -o /dev/null -w '%{http_code}\n' -X POST $API/api/v1/dev/simulate-vendor-reply \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{}'   # expect 404
```

Then in the UI: add a vendor → create an RFQ → upload a quote → open the comparison →
draft a counter-offer → award → approve as an APPROVER → download the PO PDF.

---

## 6. Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| Container exits with `Refusing to start in production with unsafe configuration` | The security gate listed the reason in the log line above | Fix the named variable(s); all errors are printed together |
| `CORS_ORIGINS must list exactly one origin` | More than one origin in production | Keep only the web app origin |
| `502` from the web app | `BACKEND_INTERNAL_URL` wrong or API unhealthy | `curl $API/health`; check the service name inside the compose network |
| Login works, every page 401s | Clock skew between containers | Enable NTP; tokens are 30 min TTL with `iat` |
| Uploads fail with `UNSUPPORTED_FILE_TYPE` | File is not really PDF/XLSX/CSV/PNG/JPG | Re-export the quotation; the API sniffs magic bytes, not extensions |
| `429` during demos | `RATE_LIMIT_PER_MINUTE` too low for the audience | Raise it, or use Redis-backed limits per org |
| PDFs missing in the S3 bucket | `S3_*` incomplete | Check `/ready` output for the storage probe |
