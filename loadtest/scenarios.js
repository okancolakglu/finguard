// k6 load test for the FinGuard API. Run with `make loadtest` (see README "Performance").
// Scenarios run one after another so each is measured on its own:
//   login        argon2 password verification + refresh-token write
//   transfers    distinct source and destination accounts, unique idempotency keys
//   replay       the same idempotency key again and again (Redis fast path)
//   hot_account  many payers, one merchant account: row-lock contention
import http from 'k6/http';
import { check } from 'k6';
import exec from 'k6/execution';

const BASE = __ENV.BASE_URL || 'http://api:8000/api/v1';
const ADMIN_EMAIL = __ENV.ADMIN_EMAIL;
const ADMIN_PASSWORD = __ENV.ADMIN_PASSWORD;
const USERS = Number(__ENV.USERS || 60);
const SCENARIO_SECONDS = Number(__ENV.SCENARIO_SECONDS || 30);
// Init code runs once per VU, so values shared with the scenarios come from setup().
const RUN = `${Date.now()}`;
const PASSWORD = `lt-${RUN}-violet-tram`;
const JSON_HEADERS = { 'Content-Type': 'application/json' };
const SCENARIOS = ['login', 'transfers', 'replay', 'hot_account'];

function scenario(name, vus, index) {
  return {
    executor: 'constant-vus',
    exec: name === 'hot_account' ? 'hotAccount' : name,
    vus,
    duration: `${SCENARIO_SECONDS}s`,
    startTime: `${index * (SCENARIO_SECONDS + 5)}s`,
  };
}

const perScenario = {};
for (const name of SCENARIOS) {
  // Thresholds that always pass make k6 report per-scenario sub-metrics.
  perScenario[`http_req_duration{scenario:${name}}`] = ['max>=0'];
  perScenario[`http_req_failed{scenario:${name}}`] = ['rate>=0'];
  perScenario[`http_reqs{scenario:${name}}`] = ['count>=0'];
}

export const options = {
  setupTimeout: '10m',
  scenarios: {
    login: scenario('login', 10, 0),
    transfers: scenario('transfers', 20, 1),
    replay: scenario('replay', 20, 2),
    hot_account: scenario('hot_account', 50, 3),
  },
  thresholds: perScenario,
  summaryTrendStats: ['avg', 'med', 'p(95)', 'p(99)', 'max'],
};

function post(path, body, token, extraHeaders = {}) {
  const headers = { ...JSON_HEADERS, ...extraHeaders };
  if (token) headers.Authorization = `Bearer ${token}`;
  return http.post(`${BASE}${path}`, JSON.stringify(body), { headers });
}

function mustJson(response, expected, what) {
  if (response.status !== expected) {
    throw new Error(`${what}: HTTP ${response.status} ${response.body}`);
  }
  return response.json();
}

function accessToken(email) {
  return mustJson(post('/auth/login', { email, password: PASSWORD }), 200, 'login').access_token;
}

function newUser(name) {
  const email = `${name}-${RUN}@loadtest.example`;
  mustJson(post('/auth/register', { email, password: PASSWORD }), 201, 'register');
  const token = accessToken(email);
  const account = mustJson(post('/accounts', { currency: 'EUR' }, token), 201, 'account').id;
  return { email, token, account };
}

export function setup() {
  const admin = mustJson(
    post('/auth/login', { email: ADMIN_EMAIL, password: ADMIN_PASSWORD }),
    200,
    'admin login',
  ).access_token;
  const users = [];
  for (let i = 0; i < USERS; i += 1) {
    const user = newUser(`payer${i}`);
    mustJson(
      post(`/admin/accounts/${user.account}/deposit`, { amount: '1000000' }, admin),
      201,
      'deposit',
    );
    users.push(user);
  }
  return { run: RUN, password: PASSWORD, users, merchant: newUser('merchant') };
}

function transfer(user, destination, key) {
  const response = post(
    '/transfers',
    { source_account_id: user.account, destination_account_id: destination, amount: '1.00' },
    user.token,
    { 'Idempotency-Key': key },
  );
  check(response, { 'transfer 201': (r) => r.status === 201 });
  return response;
}

function payer(data) {
  return data.users[(exec.vu.idInTest - 1) % data.users.length];
}

export function login(data) {
  const user = payer(data);
  const response = post('/auth/login', { email: user.email, password: data.password });
  check(response, { 'login 200': (r) => r.status === 200 });
}

export function transfers(data) {
  const index = (exec.vu.idInTest - 1) % data.users.length;
  const destination = data.users[(index + 1) % data.users.length].account;
  transfer(payer(data), destination, `t-${data.run}-${exec.vu.idInTest}-${exec.vu.iterationInScenario}`);
}

export function replay(data) {
  const index = (exec.vu.idInTest - 1) % data.users.length;
  const destination = data.users[(index + 1) % data.users.length].account;
  const response = transfer(payer(data), destination, `r-${data.run}-${exec.vu.idInTest}`);
  if (exec.vu.iterationInScenario > 0) {
    check(response, { replayed: (r) => r.headers['Idempotent-Replayed'] === 'true' });
  }
}

export function hotAccount(data) {
  transfer(payer(data), data.merchant.account, `h-${data.run}-${exec.vu.idInTest}-${exec.vu.iterationInScenario}`);
}

function row(name, metrics) {
  const duration = metrics[`http_req_duration{scenario:${name}}`].values;
  const failed = metrics[`http_req_failed{scenario:${name}}`].values.rate;
  const count = metrics[`http_reqs{scenario:${name}}`].values.count;
  const ms = (v) => v.toFixed(1).padStart(8);
  return `${name.padEnd(12)}${String(count).padStart(8)}${(count / SCENARIO_SECONDS).toFixed(1).padStart(9)}`
    + `${ms(duration.med)}${ms(duration['p(95)'])}${ms(duration['p(99)'])}`
    + `${(failed * 100).toFixed(2).padStart(9)}%`;
}

export function handleSummary(data) {
  const header = `${'scenario'.padEnd(12)}${'requests'.padStart(8)}${'req/s'.padStart(9)}`
    + `${'p50 ms'.padStart(8)}${'p95 ms'.padStart(8)}${'p99 ms'.padStart(8)}${'errors'.padStart(10)}`;
  const table = [header, ...SCENARIOS.map((name) => row(name, data.metrics))].join('\n');
  return {
    stdout: `\n${table}\n\nchecks passed: ${(data.metrics.checks.values.rate * 100).toFixed(2)}%\n`,
    '/results/summary.json': JSON.stringify(data, null, 2),
    '/results/summary.txt': `${table}\n`,
  };
}
