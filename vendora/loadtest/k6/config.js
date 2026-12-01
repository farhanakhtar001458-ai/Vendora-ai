/**
 * Configuration + safety rails for the Vendora load tests.
 *
 * Everything is driven by environment variables so the same script can point at
 * a laptop, a staging box or a production node without edits:
 *
 *   TARGET_URL           http://localhost:8000          base URL of the API
 *   API_PREFIX           /api/v1                        API version prefix
 *   LOAD_EMAIL           admin@northforge.example       seeded demo admin
 *   LOAD_PASSWORD        Vendora@2026                   seeded demo password
 *   SCENARIO             smoke | rps | vu | spike | soak
 *
 * The non-local guard exists so nobody accidentally aims a 200 req/s test at a
 * host they do not control. It is not a legal control - it is a seatbelt.
 */

const LOCAL_NAMES = ['localhost', '0.0.0.0', '::1', '[::1]'];
const PRIVATE_V4 = [
  /^127\./,
  /^10\./,
  /^192\.168\./,
  /^172\.(1[6-9]|2\d|3[01])\./,
];

/** Extract the hostname from a URL without relying on WHATWG `URL`. */
export function hostOf(url) {
  return url
    .replace(/^[a-z][a-z0-9+.-]*:\/\//i, '')
    .split('/')[0]
    .replace(/:\d+$/, '')
    .toLowerCase();
}

export function isLocalHost(host) {
  if (LOCAL_NAMES.includes(host)) return true;
  if (host === '[::1]') return true;
  return PRIVATE_V4.some((pattern) => pattern.test(host));
}

function envInt(name, fallback) {
  const raw = __ENV[name];
  if (raw === undefined || raw === '') return fallback;
  const parsed = parseInt(raw, 10);
  if (isNaN(parsed)) throw new Error(`${name} must be an integer, got "${raw}"`);
  return parsed;
}

function envBool(name, fallback) {
  const raw = __ENV[name];
  if (raw === undefined || raw === '') return fallback;
  return ['1', 'true', 'yes', 'on'].includes(String(raw).toLowerCase());
}

export function loadConfig() {
  const baseUrl = (__ENV.TARGET_URL || 'http://localhost:8000').replace(/\/+$/, '');
  const host = hostOf(baseUrl);

  return {
    baseUrl,
    host,
    isLocal: isLocalHost(host),
    apiPrefix: (__ENV.API_PREFIX || '/api/v1').replace(/\/+$/, ''),
    email: __ENV.LOAD_EMAIL || 'admin@northforge.example',
    password: __ENV.LOAD_PASSWORD || 'Vendora@2026',
    scenario: (__ENV.SCENARIO || 'smoke').toLowerCase(),
    thinkTimeMin: parseFloat(__ENV.THINK_TIME_MIN || '0.4'),
    thinkTimeMax: parseFloat(__ENV.THINK_TIME_MAX || '1.2'),
    /** Include the unauthenticated /health endpoint in the mix (5% of traffic). */
    includeHealth: envBool('INCLUDE_HEALTH', true),
    allowNonLocal: __ENV.ALLOW_NONLOCAL === '1',
    summaryDir: __ENV.SUMMARY_DIR || 'loadtest/results',
    tags: { testid: __ENV.TEST_ID || 'manual' },
  };
}

/**
 * Refuse to run against a non-local target unless the operator explicitly opts in.
 * Throw early - inside `setup()` - so no traffic is sent before the check passes.
 */
export function assertSafeTarget(cfg) {
  if (cfg.isLocal || cfg.allowNonLocal) return;
  throw new Error(
    [
      '',
      '  Refusing to send load traffic to ' + cfg.host + ' (not a local/private address).',
      '',
      '  Only proceed if ALL of the following are true:',
      '    - the target is yours, or you have written permission from its owner',
      '    - you are outside peak hours, or the owner asked for this window',
      '    - you can watch the target (logs, dashboards) while the test runs',
      '',
      '  Then re-run with ALLOW_NONLOCAL=1.',
      '',
    ].join('\n'),
  );
}

export { envInt, envBool };
