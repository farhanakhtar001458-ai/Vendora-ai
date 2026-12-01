/**
 * Executor presets. One is selected per run via SCENARAIO.
 *
 *  smoke  - 2 VUs, 30s. Proves the script, auth and data setup work. Always run first.
 *  rps    - ramping arrival rate. THE capacity test: asks "how many requests per
 *           second before latency/errors degrade", which is what you actually want
 *           to know. Requires the rate limiter to be raised on the target.
 *  vu     - ramping virtual users. Answers "how many concurrent users".
 *  spike  - sudden jump to peak and back. Tests queueing and recovery.
 *  soak   - steady load for a long time. Finds leaks, connection-pool exhaustion.
 */

import { envInt } from './config.js';

/**
 * Parse "10:1m,50:2m,0:30s" into k6 stage objects.
 * Each entry is `target:duration`; duration uses k6 syntax (30s, 2m, 1m30s).
 */
export function parseStages(spec, fallback) {
  const raw = spec || fallback;
  return raw
    .split(',')
    .map((chunk) => chunk.trim())
    .filter(Boolean)
    .map((chunk) => {
      const idx = chunk.indexOf(':');
      if (idx === -1) throw new Error(`Bad stage "${chunk}" - expected target:duration`);
      const target = parseInt(chunk.slice(0, idx).trim(), 10);
      const duration = chunk.slice(idx + 1).trim();
      if (isNaN(target) || !duration) throw new Error(`Bad stage "${chunk}"`);
      return { target, duration };
    });
}

export function buildScenarios(cfg) {
  switch (cfg.scenario) {
    case 'smoke':
      return {
        smoke: {
          executor: 'constant-vus',
          vus: envInt('SMOKE_VUS', 2),
          duration: __ENV.SMOKE_DURATION || '30s',
          gracefulStop: '10s',
        },
      };

    case 'rps': {
      const stages = parseStages(
        __ENV.RPS_STAGES,
        '5:30s,20:2m,50:2m,100:2m,150:2m,0:30s',
      );
      const maxRate = stages.reduce((max, s) => Math.max(max, s.target), 1);
      return {
        // Arrival-rate executor: the load is defined in requests/second, so a slow
        // server cannot quietly reduce pressure by making requests take longer.
        capacity: {
          executor: 'ramping-arrival-rate',
          startRate: envInt('RPS_START', 5),
          timeUnit: '1s',
          preAllocatedVUs: envInt('RPS_PRE_VUS', Math.max(20, Math.ceil(maxRate * 2))),
          maxVUs: envInt('RPS_MAX_VUS', Math.max(100, Math.ceil(maxRate * 12))),
          stages,
          gracefulStop: '20s',
        },
      };
    }

    case 'vu': {
      const stages = parseStages(__ENV.VU_STAGES, '10:1m,50:2m,100:3m,150:2m,0:1m');
      return {
        ramp: {
          executor: 'ramping-vus',
          startVUs: 0,
          stages,
          gracefulRampDown: '20s',
        },
      };
    }

    case 'spike': {
      const peak = envInt('SPIKE_VUS', 200);
      return {
        spike: {
          executor: 'ramping-vus',
          startVUs: 0,
          stages: [
            { target: Math.round(peak / 10), duration: '30s' }, // warm
            { target: peak, duration: '20s' }, // slam
            { target: peak, duration: '1m' }, // hold
            { target: 0, duration: '30s' }, // recover
            { target: 0, duration: '30s' }, // observe recovery
          ],
          gracefulRampDown: '15s',
        },
      };
    }

    case 'soak':
      return {
        soak: {
          executor: 'constant-vus',
          vus: envInt('SOAK_VUS', 25),
          duration: __ENV.SOAK_DURATION || '20m',
          gracefulStop: '30s',
        },
      };

    default:
      throw new Error(
        `Unknown SCENARIO "${cfg.scenario}". Use one of: smoke, rps, vu, spike, soak.`,
      );
  }
}

export function pickThresholds(cfg) {
  const common = {
    checks: ['rate>0.99'],
    http_req_duration: ['p(95)<800', 'p(99)<2000'],
  };

  if (cfg.scenario === 'smoke') {
    return {
      ...common,
      http_req_failed: ['rate<0.001'],
      // A smoke test must not trip the limiter at all.
      rate_limited: ['count==0'],
    };
  }

  if (cfg.scenario === 'rps') {
    return {
      ...common,
      // Traffic-budget test: we expect SOME failure at the top stages. The run is
      // "passed" if the app stays sub-800ms p95 while it can serve the offered load.
      http_req_failed: ['rate<0.05'],
      auth_errors: ['count==0'],
    };
  }

  return {
    ...common,
    http_req_failed: ['rate<0.01'],
    auth_errors: ['count==0'],
  };
}

export function buildOptions(cfg) {
  return {
    scenarios: buildScenarios(cfg),
    thresholds: pickThresholds(cfg),
    // Deliberately false: `setup()` parses JSON (login + fixture discovery), and
    // discarding bodies would also discard it there. Payloads are small.
    discardResponseBodies: false,
    summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
    noConnectionReuse: false,
    userAgent: 'vendora-loadtest/1.0',
    tags: cfg.tags,
  };
}
