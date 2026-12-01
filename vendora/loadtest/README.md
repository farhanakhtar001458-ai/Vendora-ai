# Load testing Vendora

Measure how much traffic the API actually serves before it stops meeting its own
2026-era latency budget. The output is a number you can size infrastructure
against — not a crash.

```
offered load ──►  where does p95 cross 800ms?  ──►  where do errors start?
                 (that is your capacity)          (that is your headroom)
```

## Rules of engagement

Load testing is normal engineering. Aiming it at the wrong host is not, and a
flood from one IP teaches you almost nothing anyway — you saturate your own
uplink long before you find the server's limit.

1. **Target your own staging stack first.** `docker compose up` locally, or a
   staging box that shares the production image and instance class.
2. **Production only with the host's blessing.** AWS treats unsolicited
   flood-shaped traffic from EC2 as abuse and suspends accounts for it. If you
   must, open a support ticket first and run off-peak.
3. **Watch the target while the test runs** (CPU/memory, Postgres `pg_stat_activity`,
   backend logs). A test you cannot observe is just a load spike.
4. **Ramp, don't slam.** Every preset here except `spike` ramps deliberately.
   The ramp is where the information is.
5. Know the stop: kill the run if the target stops answering, and confirm its
   health check recovers afterwards.

The script refuses non-local targets unless you pass `ALLOW_NONLOCAL=1`. That is
a seatbelt, not a permission slip.

## Install k6

```bash
# macOS
brew install k6

# Debian/Ubuntu
sudo gpg -k && sudo gpg --no-default-keyring \
  --keyring /usr/share/keyrings/k6-archive-keyring.gpg \
  --keyserver hkp://keyserver.ubuntu.com:80 \
  --recv-keys C5AD17C747E3415A3642D57D77C6C491D6AC1D69
echo "deb [signed-by=/usr/share/keyrings/k6-archive-keyring.gpg] https://dl.k6.io/deb stable main" \
  | sudo tee /etc/apt/sources.list.d/k6.list
sudo apt-get update && sudo apt-get install k6

# or, without installing anything
docker run --rm -i --network host -v "$PWD:/src" -w /src grafana/k6 run loadtest/k6/loadtest.js
```

## Scenarios

| `SCENARIO` | What it answers | Default shape |
| --- | --- | --- |
| `smoke` | Does the script work end to end? | 2 VUs, 30s |
| `rps` | **How many requests/second can it serve?** | arrival rate 5 → 150 req/s |
| `vu` | How many concurrent users can it hold? | 0 → 150 VUs |
| `spike` | What happens when traffic triples in 20s? | 0 → 200 VUs, hold, recover |
| `soak` | What breaks after an hour? (leaks, pool exhaustion) | 25 VUs, 20m |

Always run `smoke` first. It logs in, finds real RFQ IDs, and proves the fixtures
exist — so a later capacity run cannot quietly measure 404s.

```bash
# 1. local stack
docker compose up -d
python scripts/seed.py
./loadtest/run.sh smoke

# 2. find the capacity knee on staging
TARGET_URL=https://staging.example.com \
SCENARIO=rps RPS_STAGES="10:1m,50:2m,100:2m,200:2m,300:2m,0:30s" \
LOAD_EMAIL=admin@northforge.example LOAD_PASSWORD='Vendora@2026' \
ALLOW_NONLOCAL=1 \
./loadtest/run.sh rps
```

Reports land in `loadtest/results/` as `.md` (human) and `.json` (for history).

## Read this before trusting an `rps` number

The API ships with its own rate limiter and it will fire long before the app
degrades. From `backend/app/middleware/rate_limit.py` and `config.py`:

- limit is **240 requests/minute per client IP** (`RATE_LIMIT_PER_MINUTE`)
- the key is the client IP, taken from `X-Forwarded-For` or the socket peer
- a single k6 machine is a **single IP**, so every VU shares one bucket

A k6 box offering 100 req/s hits the limiter instantly and every response is a
429. The run then measures the limiter, not the API. Fix it on the **target**:

```bash
RATE_LIMIT_PER_MINUTE=1000000 docker compose -f docker-compose.prod.yml up -d backend
```

Note that raising the limit does not remove the limiter's cost: it performs a
Redis `INCR` round-trip on **every** non-exempt request. At a few hundred req/s
that round-trip is itself the first bottleneck you will measure. If you want pure
application capacity, temporarily remove `RateLimitMiddleware` from the staging
build and re-run; the difference between the two runs is the cost of rate limiting.

`/health` is exempt from the limiter, which makes it the right endpoint for a
network/CPU baseline. `/ready` is not exempt **and** does a real `SELECT 1` — use
it to watch the database specifically.

## Where this codebase will break first

Written down so the results are not a surprise. In rough order of likelihood:

| # | Suspect | Why | Metric to watch |
| --- | --- | --- | --- |
| 1 | Rate limiter | Redis `INCR` per request + `BaseHTTPMiddleware` overhead on every path | `rate_limited` count, p95 on all endpoints rising together |
| 2 | `/dashboard/summary` | several `COUNT(*)` aggregates plus full row loads of pending/issued POs per call | per-endpoint p95 for `GET /dashboard/summary` |
| 3 | `/rfqs/{id}/comparison` | joins quotes × vendors, computes landed cost in Python | p95 of `comparison`, CPU on the backend container |
| 4 | Uvicorn workers | `WEB_CONCURRENCY` defaults to **2** in production, on a 2-CPU / 1-GB container | CPU pegged at 2 cores while p95 climbs |
| 5 | DB pool | `pool_size=10, max_overflow=20` **per worker** → up to 60 connections vs Postgres default `max_connections=100` | `pg_stat_activity` nearing 100, "connection refused" in logs |
| 6 | Postgres itself | shared container limits, single node | `pg_stat_database`, slow query log |

The first three are application-level: they fall over with the server at 30% CPU.
The last three are capacity limits you solve with workers, replicas or a bigger
instance class — not with code.

## Knobs

| Variable | Default | Meaning |
| --- | --- | --- |
| `TARGET_URL` | `http://localhost:8000` | API base URL, no trailing slash |
| `SCENARIO` | `smoke` | `smoke` \| `rps` \| `vu` \| `spike` \| `soak` |
| `LOAD_EMAIL` / `LOAD_PASSWORD` | seeded admin | credentials for the demo tenant |
| `RPS_START` / `RPS_STAGES` | `5` / see above | arrival-rate ramp, `target:duration` pairs |
| `VU_STAGES` | `10:1m,50:2m,100:3m,150:2m,0:1m` | virtual-user ramp |
| `SPIKE_VUS` | `200` | spike peak |
| `SOAK_VUS` / `SOAK_DURATION` | `25` / `20m` | soak shape |
| `THINK_TIME_MIN` / `MAX` | `0.4` / `1.2` | seconds of pause between requests per VU |
| `INCLUDE_HEALTH` | `true` | keep 5% of traffic on `/health` as a baseline |
| `ALLOW_NONLOCAL` | unset | required for non-private targets |
| `SUMMARY_DIR` | `loadtest/results` | where reports are written |

## Reading the report

The markdown summary gives you three things worth acting on:

- **Per-endpoint p95, slowest first.** One endpoint pulling away from the pack is
  an application bug (missing index, N+1, Python-side loop). Everything rising
  together is a capacity ceiling.
- **`rate limited (429)` count.** Non-zero means the run was invalid — see above.
- **`failed requests` %.** Cross-check it against `server errors (5xx)`; a 1%
  failure rate made of 4xx is a test bug, made of 5xx is your app giving up.

Your capacity number is the **offered rate at the last stage before p95 crossed
800ms or errors crossed 1%** — not the highest rate you managed to send. Size
infrastructure to that number minus 30% headroom, and re-run the same script
after every significant change so you notice regressions.
