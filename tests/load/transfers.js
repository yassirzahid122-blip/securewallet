// k6 load test: 500 transfers at the same moment, then check that no money was lost.
//
// Run against the Docker stack (see docs/load-test-results.md):
//   docker run --rm --network securewallet_default -v "$PWD/tests/load:/scripts" \
//     -e BASE_URL=http://api:8000 grafana/k6:2.4.0 run /scripts/transfers.js
//
// setup()    registers 50 users, each with a wallet holding 1,000.00 MAD.
// default()  500 virtual users each send one transfer at once: random sender, recipient
//            and amount (up to 500.00 MAD, so some are refused for lack of funds).
//            One in five retries the exact same request with the same Idempotency-Key,
//            like a phone on a bad network: the retry must replay, not pay twice.
// teardown() reads every balance. They must still sum to exactly what was deposited,
//            none may be negative. Any difference counts as a balance error.

import http from "k6/http";
import { check } from "k6";
import { Counter } from "k6/metrics";

const BASE = __ENV.BASE_URL || "http://localhost:8000";
const USERS = 50;
const START_BALANCE = 100_000; // 1,000.00 MAD in centimes
const TRANSFERS = 500;
const PASSWORD = "load-test-password-123";

const balanceErrors = new Counter("balance_errors");
const unexpectedStatus = new Counter("unexpected_status");
const transfersOk = new Counter("transfers_ok");
const transfersRefused = new Counter("transfers_refused");
const retriesReplayed = new Counter("retries_replayed");

export const options = {
  setupTimeout: "5m",
  scenarios: {
    transfers: {
      // 500 virtual users, 500 iterations: every user sends one transfer, all at once.
      executor: "shared-iterations",
      vus: TRANSFERS,
      iterations: TRANSFERS,
      maxDuration: "3m",
    },
  },
  thresholds: {
    balance_errors: ["count==0"],
    unexpected_status: ["count==0"],
    "http_req_duration{name:POST /transfers}": ["p(95)<10000"],
    "http_reqs{name:POST /transfers}": ["count>=500"],
  },
};

const json = { "Content-Type": "application/json" };

function auth(token, extra = {}) {
  return { headers: { ...json, Authorization: `Bearer ${token}`, ...extra } };
}

function mustBe(res, status, what) {
  if (res.status !== status) {
    throw new Error(`${what}: expected ${status}, got ${res.status} ${res.body}`);
  }
  return res.json();
}

export function setup() {
  const run = Date.now();
  const users = [];
  for (let i = 0; i < USERS; i++) {
    const email = `load-${run}-${i}@example.com`;
    mustBe(
      http.post(`${BASE}/auth/register`, JSON.stringify({ email, password: PASSWORD }), {
        headers: json,
      }),
      201,
      "register",
    );
    const token = mustBe(
      http.post(`${BASE}/auth/login`, { username: email, password: PASSWORD }),
      200,
      "login",
    ).access_token;
    const wallet = mustBe(
      http.post(`${BASE}/wallets`, JSON.stringify({ currency: "MAD" }), auth(token)),
      201,
      "wallet",
    ).id;
    mustBe(
      http.post(
        `${BASE}/wallets/${wallet}/deposits`,
        JSON.stringify({ amount: START_BALANCE }),
        auth(token, { "Idempotency-Key": `load-${run}-deposit-${i}` }),
      ),
      201,
      "deposit",
    );
    users.push({ token, wallet });
  }
  // Marks the start of the load phase, so its own duration can be reported (k6's
  // per-second rates are averaged over the whole run, slow Argon2 sign-ups included).
  return { users, run, total: USERS * START_BALANCE, loadStart: Date.now() };
}

export default function (data) {
  const { users } = data;
  const from = Math.floor(Math.random() * users.length);
  let to = Math.floor(Math.random() * (users.length - 1));
  if (to >= from) to += 1; // a different user
  const amount = 1 + Math.floor(Math.random() * 50_000); // 0.01 to 500.00 MAD
  const key = `load-${data.run}-vu${__VU}-it${__ITER}`;
  const body = JSON.stringify({
    from_wallet_id: users[from].wallet,
    to_wallet_id: users[to].wallet,
    amount,
  });
  const params = {
    ...auth(users[from].token, { "Idempotency-Key": key }),
    tags: { name: "POST /transfers" },
  };

  const res = http.post(`${BASE}/transfers`, body, params);
  if (res.status === 201) transfersOk.add(1);
  else if (res.status === 409) transfersRefused.add(1); // insufficient funds: expected
  else unexpectedStatus.add(1);
  check(res, { "201 or 409": (r) => r.status === 201 || r.status === 409 });

  // One in five: the "network failed, retry" case. Same key, same body.
  if (res.status === 201 && Math.random() < 0.2) {
    const retry = http.post(`${BASE}/transfers`, body, params);
    const replayed =
      retry.status === 201 &&
      retry.headers["Idempotent-Replayed"] === "true" &&
      retry.json().id === res.json().id;
    if (replayed) retriesReplayed.add(1);
    else balanceErrors.add(1); // a retry that is not a replay could be a double payment
    check(retry, { "retry is a replay": () => replayed });
  }
}

export function teardown(data) {
  const loadSeconds = (Date.now() - data.loadStart) / 1000;
  console.log(`load phase: ${loadSeconds.toFixed(2)} s for ${TRANSFERS} transfers plus retries`);
  let sum = 0;
  let negative = 0;
  for (const user of data.users) {
    const balance = mustBe(
      http.get(`${BASE}/wallets/${user.wallet}`, auth(user.token)),
      200,
      "balance",
    ).balance;
    sum += balance;
    if (balance < 0) negative += 1;
  }
  console.log(
    `ledger check: ${data.users.length} wallets hold ${sum} centimes, ` +
      `expected ${data.total}; negative balances: ${negative}`,
  );
  if (sum !== data.total) balanceErrors.add(1);
  if (negative > 0) balanceErrors.add(negative);
}
