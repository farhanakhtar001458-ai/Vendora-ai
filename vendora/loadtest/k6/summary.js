/**
 * Report writer. Prints a markdown dashboard to stdout and saves both a
 * machine-readable JSON blob and the markdown to SUMMARY_DIR.
 */

function metric(data, name) {
  return data.metrics && data.metrics[name] ? data.metrics[name] : null;
}

function fmt(value, digits) {
  if (value === undefined || value === null || isNaN(value)) return '-';
  return Number(value).toFixed(digits === undefined ? 1 : digits);
}

function row(cells) {
  return '| ' + cells.join(' | ') + ' |';
}

function overallTable(data) {
  const duration = metric(data, 'http_req_duration');
  const failed = metric(data, 'http_req_failed');
  const requests = metric(data, 'http_reqs');
  const vus = metric(data, 'vus_max');
  const checks = metric(data, 'checks');

  const lines = [
    `| requests | ${fmt(requests && requests.values.count, 0)} |`,
    `| peak VUs | ${fmt(vus && vus.values.value, 0)} |`,
    `| throughput | ${fmt(requests && requests.values.rate, 1)} req/s |`,
    `| latency p50 | ${fmt(duration && duration.values['p(50)'], 0)} ms |`,
    `| latency p95 | ${fmt(duration && duration.values['p(95)'], 0)} ms |`,
    `| latency p99 | ${fmt(duration && duration.values['p(99)'], 0)} ms |`,
    `| failed requests | ${fmt(failed && failed.values.rate * 100, 2)} % |`,
    `| checks passed | ${fmt(checks && checks.values.rate * 100, 2)} % |`,
  ];

  const extra = [
    ['rate limited (429)', 'rate_limited'],
    ['auth errors (401/403)', 'auth_errors'],
    ['server errors (5xx)', 'server_errors'],
    ['client errors (4xx)', 'client_errors'],
  ];
  for (const [label, key] of extra) {
    const m = metric(data, key);
    const count = m && m.values ? m.values.count : 0;
    if (count) lines.push(`| ${label} | ${fmt(count, 0)} |`);
  }

  return ['| metric | value |', '| --- | --- |'].concat(lines).join('\n');
}

/** Per-endpoint latency, from k6's `http_req_duration{name:...}` sub-metrics. */
function endpointTable(data) {
  const rows = [];
  Object.keys(data.metrics || {})
    .filter((key) => key.indexOf('http_req_duration{name:') === 0)
    .forEach((key) => {
      const values = data.metrics[key].values;
      const name = key.replace('http_req_duration{name:', '').replace(/}$/, '');
      if (name.indexOf('fixtures') !== -1) return;
      rows.push({
        name,
        p95: values['p(95)'],
        p99: values['p(99)'],
        max: values.max,
      });
    });

  if (rows.length === 0) return '_No per-endpoint breakdown available._';

  rows.sort((a, b) => b.p95 - a.p95);
  return [
    '| endpoint | p95 | p99 | max |',
    '| --- | --- | --- | --- |',
  ]
    .concat(rows.map((r) => row([`\`${r.name}\``, `${fmt(r.p95, 0)} ms`, `${fmt(r.p99, 0)} ms`, `${fmt(r.max, 0)} ms`])))
    .join('\n');
}

function failedThresholds(data) {
  const broken = [];
  Object.keys(data.metrics || {}).forEach((key) => {
    const m = data.metrics[key];
    if (!m.thresholds) return;
    Object.keys(m.thresholds).forEach((expr) => {
      const t = m.thresholds[expr];
      if (t && t.ok === false) broken.push(`${key}: ${expr}`);
    });
  });
  return broken;
}

/** Slowest endpoint p95, from k6's `http_req_duration{name:...}` sub-metrics. */
function worstEndpoint(data, budgetMs) {
  let worst = null;
  Object.keys(data.metrics || {})
    .filter((key) => key.indexOf('http_req_duration{name:') === 0)
    .forEach((key) => {
      const values = data.metrics[key].values;
      const name = key.replace('http_req_duration{name:', '').replace(/}$/, '');
      if (name.indexOf('fixtures') !== -1) return;
      if (!worst || values['p(95)'] > worst.p95) {
        worst = { name, p95: values['p(95)'], overBudget: values['p(95)'] > budgetMs };
      }
    });
  return worst;
}

function verdict(data) {
  const lines = [];
  const failed = metric(data, 'http_req_failed');
  const duration = metric(data, 'http_req_duration');
  const limited = metric(data, 'rate_limited');

  const requests = metric(data, 'http_reqs');
  const total = requests ? requests.values.count : 0;
  const failRate = failed ? failed.values.rate : 0;
  const p95 = duration ? duration.values['p(95)'] : 0;
  const limitedCount = limited ? limited.values.count : 0;
  const worst = worstEndpoint(data, 800);

  // 429s inflate http_req_failed. Subtract them so the headline verdict reflects
  // the app's own health, not the limiter's.
  const limitedShare = total ? limitedCount / total : 0;
  const realFailRate = Math.max(0, failRate - limitedShare);

  if (limitedCount > 0) {
    lines.push(
      `- **${limitedCount} requests were rejected with 429.** The app's own rate limiter ` +
        '(`RATE_LIMIT_PER_MINUTE`, default 240/min per IP) fired, so this run measured the ' +
        'limiter rather than the API. Raise it on the target, or drive the test from several ' +
        'source IPs, then re-run.',
    );
  }

  // A blended p95 can look healthy while one endpoint is drowning; report the
  // worst endpoint separately so that never gets missed.
  if (worst && worst.overBudget) {
    lines.push(
      `- \`${worst.name}\` is the weakest endpoint: p95 ${fmt(worst.p95, 0)}ms, above the 800ms ` +
        'budget. A single endpoint pulling away from the pack is usually an application ' +
        'problem (missing index, N+1 query, work done in Python) rather than a capacity ceiling.',
    );
  }

  if (realFailRate < 0.01 && p95 < 800 && !(worst && worst.overBudget)) {
    lines.push(
      '- Leaving 429s aside, errors stayed under 1% and every endpoint held p95 under 800ms for ' +
        'the whole run. This load was served comfortably - push the next stage higher to find the knee.',
    );
  } else {
    lines.push(
      `- Degradation showed up: ${fmt(realFailRate * 100, 2)}% non-429 failures, blended p95 ` +
        `${fmt(p95, 0)}ms. The useful number is the offered rate at the stage where p95 first ` +
        'crossed your budget - that is your honest capacity, not the peak rate you managed to send.',
    );
  }

  const broken = failedThresholds(data);
  if (broken.length) {
    lines.push('- Thresholds breached: ' + broken.map((b) => `\`${b}\``).join(', '));
  }

  return lines.join('\n');
}

export function handleSummary(data, config) {
  const scenario = config.scenario;
  const stamp = new Date().toISOString().replace(/[:.]/g, '-');

  const body = [
    `# Vendora load test - \`${scenario}\``,
    '',
    `- target: \`${config.baseUrl}\``,
    `- started: ${new Date().toISOString()}`,
    `- scenario: \`${scenario}\``,
    '',
    '## Overall',
    '',
    overallTable(data),
    '',
    '## Per endpoint (slowest first)',
    '',
    endpointTable(data),
    '',
    '## Reading this',
    '',
    verdict(data),
    '',
  ].join('\n');

  const out = { stdout: '\n' + body };

  if (config.summaryDir) {
    out[`${config.summaryDir}/${scenario}-${stamp}.md`] = body;
    out[`${config.summaryDir}/${scenario}-${stamp}.json`] = JSON.stringify(data, null, 2);
  }

  return out;
}
