// Peak shift-change load: many people sign in within minutes, open their tasks and home page, look up records
// and a dashboard. Run against a validation copy loaded with the volume data (backend/tests/perf), never production.
//   k6 run -e BASE_URL=https://ardva-val.example -e COMPANY=DEMO -e PASSWORD=... -e USERS=operator.001,operator.002 shift_change.js
// USERS: at least 120 accounts, because one account may sign in 10 times a minute. MINUTES (default 12) shortens a trial run.
// RATE (default 10) is the people arriving per second at the peak.
// Accounts: test accounts without a second factor in the validation company (mfa_required off for the test).
import http from "k6/http";
import { check, group, sleep } from "k6";

const BASE = __ENV.BASE_URL;
const USERS = (__ENV.USERS || "").split(",").filter(Boolean);
const H = { headers: { "Content-Type": "application/json", "X-Ardva-Client": "web" } };

const M = Number(__ENV.MINUTES || 12) * 5;  // seconds per twelfth
const RATE = Number(__ENV.RATE || 10);
export const options = {
  scenarios: {
    shift_change: { executor: "ramping-arrival-rate", startRate: 1, timeUnit: "1s", preAllocatedVUs: 200, maxVUs: 400,
                    stages: [{ target: RATE, duration: `${2 * M}s` }, { target: RATE, duration: `${8 * M}s` }, { target: 1, duration: `${2 * M}s` }] },
  },
  thresholds: {
    "http_req_failed": ["rate<0.01"],
    "http_req_duration{name:sign_in}": ["p(95)<1500"],
    "http_req_duration{name:tasks}": ["p(95)<1000"],
    "http_req_duration{name:list}": ["p(95)<1000"],
    "http_req_duration{name:dashboard}": ["p(95)<3000"],
  },
};

export default function () {
  const user = USERS[Math.floor(Math.random() * USERS.length)];
  const jar = http.cookieJar();
  jar.clear(BASE);
  group("sign in", () => {
    const r = http.post(`${BASE}/api/v1/auth/sign-in`, JSON.stringify({ company_code: __ENV.COMPANY, username: user, password: __ENV.PASSWORD }),
                        { ...H, tags: { name: "sign_in" } });
    check(r, { "signed in": (x) => x.status === 200 && x.json("stage") === "done" });
  });
  group("start of shift", () => {
    check(http.get(`${BASE}/api/v1/auth/me`, { tags: { name: "me" } }), { "me": (x) => x.status === 200 });
    check(http.get(`${BASE}/api/v1/tasks`, { tags: { name: "tasks" } }), { "tasks": (x) => x.status === 200 });
    sleep(1);
    check(http.get(`${BASE}/api/v1/deviations?open_only=true`, { tags: { name: "list" } }), { "deviations": (x) => x.status === 200 });
    check(http.get(`${BASE}/api/v1/engineering/work_orders?open_only=true`, { tags: { name: "list" } }), { "work orders": (x) => x.status === 200 || x.status === 403 });
    if (Math.random() < 0.2) {
      check(http.get(`${BASE}/api/v1/analytics/dashboards/executive`, { tags: { name: "dashboard" } }), { "dashboard": (x) => x.status === 200 || x.status === 403 });
    }
  });
  sleep(Math.random() * 3);
}
