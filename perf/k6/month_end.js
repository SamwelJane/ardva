// Month-end: managers open every dashboard and KPI page for the month just ended while reports are prepared.
//   k6 run -e BASE_URL=... -e COMPANY=DEMO -e PASSWORD=... -e USER=director.001 -e MONTH=2026-11 month_end.js
import http from "k6/http";
import { check, sleep } from "k6";

const BASE = __ENV.BASE_URL;
const BOARDS = ["executive", "quality", "manufacturing", "laboratory", "engineering", "maintenance", "reliability", "validation", "warehouse", "ai"];
const H = { headers: { "Content-Type": "application/json", "X-Ardva-Client": "web" } };

export const options = {
  vus: 25, duration: `${__ENV.MINUTES || 10}m`,
  thresholds: { "http_req_failed": ["rate<0.01"], "http_req_duration{name:dashboard}": ["p(95)<3000"], "http_req_duration{name:kpi}": ["p(95)<2000"] },
};

export function setup() {
  const r = http.post(`${BASE}/api/v1/auth/sign-in`, JSON.stringify({ company_code: __ENV.COMPANY, username: __ENV.USER, password: __ENV.PASSWORD }), H);
  check(r, { "signed in": (x) => x.status === 200 });
  return { cookies: http.cookieJar().cookiesForURL(BASE) };
}

export default function (data) {
  const jar = http.cookieJar();
  for (const [k, v] of Object.entries(data.cookies)) jar.set(BASE, k, v[0]);
  const board = BOARDS[Math.floor(Math.random() * BOARDS.length)];
  check(http.get(`${BASE}/api/v1/analytics/dashboards/${board}?month=${__ENV.MONTH}`, { tags: { name: "dashboard" } }), { ok: (x) => x.status === 200 });
  const kpi = `KPI-${String(1 + Math.floor(Math.random() * 63)).padStart(2, "0")}`;
  check(http.get(`${BASE}/api/v1/analytics/kpis/${kpi}?month=${__ENV.MONTH}`, { tags: { name: "kpi" } }), { ok: (x) => x.status === 200 });
  sleep(2);
}
