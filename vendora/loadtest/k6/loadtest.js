/**
 * Vendora API load test.
 *
 * Use it to answer one question honestly: at what offered load does the API stop
 * meeting its own latency budget? It is a measurement tool, not a stress weapon -
 * it ramps, it reports, it stops.
 *
 * Quick start (local stack, 2 VUs, 30s):
 *   k6 run loadtest/k6/loadtest.js
 *
 * Capacity run against staging:
 *   SCENARIO=rps RPS_STAGES="10:1m,50:2m,100:2m,200:2m,0:30s" \
 *   TARGET_URL=https://staging.example.com ALLOW_NONLOCAL=1 \
 *   EMAIL=... PASSWORD=... k6 run loadtest/k6/loadtest.js
 *
 * See loadtest/README.md before pointing this at anything that matters.
 */

import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';
import exec from 'k6/execution';

import { loadConfig, assertSafeTarget } from './config.js';
import { buildOptions } from './scenarios.js';
import { handleSummary as writeSummary } from './summary.js';

const CONFIG = loadConfig();

export const options = buildOptions(CONFIG);

// --- custom metrics -------------------------------------------------------
// Split failures by cause: a 429 from the rate limiter is a different finding
// from a 500 out of the app, and collapsing them into one number hides which
// happened.
const rateLimited = new Counter('rate_limited');
const authErrors = new Counter('auth_errors');
const serverErrors = new Counter('server_errors');
const clientErrors = new Counter('client_errors');
const okRate = new Rate('ok_rate');
const loginDuration = new Trend('login_duration', true);

const JSON_HEADERS = { 'Content-Type': 'application/json' };

function apiUrl(path) {
  return `${CONFIG.baseUrl}${CONFIG.apiPrefix}${path}`;
}

function authHeaders(token, name) {
  return {
    headers: { Authorization: `Bearer ${token}` },
    // `name` collapses URL-templated paths into one metric each. Without it,
    // every RFQ UUID becomes its own metric and the report drowns.
    tags: { name, testid: CONFIG.tags.testid },
  };
}

// --- auth -----------------------------------------------------------------

function login() {
  const res = http.post(
    apiUrl('/auth/login'),
    JSON.stringify({ email: CONFIG.email, password: CONFIG.password }),
    {
      headers: Object.assign({}, JSON_HEADERS),
      tags: { name: 'POST /auth/login' },
    },
  );
  loginDuration.add(res.timings.duration);

  if (res.status !== 200) {
    authErrors.add(1);
    throw new Error(
      `login failed: HTTP ${res.status}. Check LOAD_EMAIL / LOAD_PASSWORD and that the tenant is seeded.`,
    );
  }

  const body = res.json();
  if (!body || !body.access_token) {
    authErrors.add(1);
    throw new Error('login returned no access_token');
  }

  const ttl = typeof body.expires_in === 'number' ? body.expires_in : 900;
  return { token: body.access_token, expiresAt: Date.now() / 1000 + ttl };
}

// --- fixtures -------------------------------------------------------------

/** Discover real IDs so GETs hit populated rows instead of 404 branches. */
function discoverFixtures(token) {
  const res = http.get(apiUrl('/rfqs?limit=10'), {
    headers: { Authorization: `Bearer ${token}` },
    tags: { name: 'GET /rfqs (fixtures)' },
  });

  if (res.status !== 200) return { rfqIds: [] };

  let items = [];
  try {
    const body = res.json();
    items = (body && body.items) || [];
  } catch (err) {
    items = [];
  }
  return { rfqIds: items.map((item) => item.id).filter(Boolean) };
}

// --- setup ----------------------------------------------------------------

export function setup() {
  assertSafeTarget(CONFIG);

  const session = login();
  const fixtures = discoverFixtures(session.token);

  if (fixtures.rfqIds.length === 0) {
    console.warn(
      '[loadtest] no RFQs found - the mix will fall back to list endpoints only. ' +
        'Run `python scripts/seed.py` to populate the demo tenant for realistic DB work.',
    );
  }

  return {
    token: session.token,
    expiresAt: session.expiresAt,
    rfqIds: fixtures.rfqIds,
  };
}

// --- per-VU session -------------------------------------------------------

const vuSessions = {};

function sessionFor(data) {
  const key = exec.vu.idInTest !== undefined ? exec.vu.idInTest : 0;
  const cached = vuSessions[key];

  // Re-login shortly before expiry. Each VU holds its own token so a refresh
  // race cannot log out other VUs.
  if (cached && Date.now() / 1000 < cached.expiresAt - 60) return cached;

  const fresh = login();
  vuSessions[key] = fresh;
  return fresh;
}

// --- response accounting --------------------------------------------------

function record(res, expectedStatus, name) {
  const ok = check(res, {
    [`${name} -> ${expectedStatus}`]: (r) => r.status === expectedStatus,
  });

  if (res.status === 429) rateLimited.add(1);
  else if (res.status === 401 || res.status === 403) authErrors.add(1);
  else if (res.status >= 500) serverErrors.add(1);
  else if (res.status >= 400) clientErrors.add(1);

  okRate.add(res.status === expectedStatus);
  return ok;
}

/** Back off politely when the limiter fires instead of hammering a closed door. */
function maybeBackOff(res) {
  if (res.status !== 429) return;
  const retryAfter = parseInt(res.headers['Retry-After'] || res.headers['retry-after'] || '1', 10);
  sleep(Math.min(Number.isNaN(retryAfter) ? 1 : retryAfter, 5));
}

// --- request mix ----------------------------------------------------------
// Weights approximate a working day on the dashboard: mostly reads, with the
// comparison endpoint (the expensive join) carrying meaningful share.

function pickRfq(data) {
  if (!data.rfqIds || data.rfqIds.length === 0) return null;
  return data.rfqIds[Math.floor(Math.random() * data.rfqIds.length)];
}

function buildMix(data) {
  const mix = [];

  if (CONFIG.includeHealth) {
    mix.push({ weight: 5, name: 'GET /health', run: () => http.get(`${CONFIG.baseUrl}/health`, { tags: { name: 'GET /health' } }) });
  }

  mix.push({
    weight: 30,
    name: 'GET /dashboard/summary',
    run: (token) => http.get(apiUrl('/dashboard/summary'), authHeaders(token, 'GET /dashboard/summary')),
  });

  mix.push({
    weight: 25,
    name: 'GET /rfqs',
    run: (token) => http.get(apiUrl('/rfqs?limit=25'), authHeaders(token, 'GET /rfqs')),
  });

  if (data.rfqIds && data.rfqIds.length > 0) {
    mix.push({
      weight: 20,
      name: 'GET /rfqs/{id}',
      run: (token) => http.get(apiUrl(`/rfqs/${pickRfq(data)}`), authHeaders(token, 'GET /rfqs/{id}')),
    });

    mix.push({
      weight: 15,
      name: 'GET /rfqs/{id}/comparison',
      run: (token) =>
        http.get(apiUrl(`/rfqs/${pickRfq(data)}/comparison`), authHeaders(token, 'GET /rfqs/{id}/comparison')),
    });

    mix.push({
      weight: 5,
      name: 'GET /rfqs/{id}/quotes',
      run: (token) =>
        http.get(apiUrl(`/rfqs/${pickRfq(data)}/quotes`), authHeaders(token, 'GET /rfqs/{id}/quotes')),
    });
  }

  return mix;
}

let mixCache = null;
function chooseFrom(mix) {
  const total = mix.reduce((sum, entry) => sum + entry.weight, 0);
  let roll = Math.random() * total;
  for (const entry of mix) {
    roll -= entry.weight;
    if (roll <= 0) return entry;
  }
  return mix[mix.length - 1];
}

// --- main -----------------------------------------------------------------

export default function (data) {
  const session = sessionFor(data);
  if (!mixCache) mixCache = buildMix(data);

  const entry = chooseFrom(mixCache);
  const res = entry.name === 'GET /health' ? entry.run() : entry.run(session.token);

  record(res, 200, entry.name);
  maybeBackOff(res);

  const jitter = CONFIG.thinkTimeMin + Math.random() * (CONFIG.thinkTimeMax - CONFIG.thinkTimeMin);
  sleep(jitter);
}

export function handleSummary(data) {
  return writeSummary(data, CONFIG);
}
