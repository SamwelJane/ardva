// Development server: rebuilds on save, serves the app and forwards /api and /platform to the API,
// as deploy/nginx/ardva.conf does in the containers. Run with: npm run dev
import "./build.mjs"; // --watch, from the npm script, keeps it rebuilding
import { readFile } from "node:fs/promises";
import http from "node:http";
import path from "node:path";

const port = Number(process.env.PORT ?? 3000);
const api = new URL(process.env.ARDVA_API ?? "http://127.0.0.1:8000");
const assets = path.resolve("dist/assets");
const types = { ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".map": "application/json" };
const csp = "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'";

function forward(req, res) {
  const upstream = http.request(
    { hostname: api.hostname, port: api.port || 80, method: req.method, path: req.url,
      headers: { ...req.headers, "x-forwarded-for": req.socket.remoteAddress, "x-forwarded-proto": "http" } },
    (answer) => { res.writeHead(answer.statusCode, answer.headers); answer.pipe(res); },
  );
  upstream.on("error", () => {
    if (res.headersSent) return res.destroy();
    res.writeHead(502, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ error: { code: "api_unreachable", message: `The API is not running at ${api.origin}.`, details: {} } }));
  });
  res.on("close", () => upstream.destroy());
  req.pipe(upstream);
}

const server = http.createServer(async (req, res) => {
  const { pathname } = new URL(req.url, "http://localhost");
  if (pathname.startsWith("/api/") || pathname.startsWith("/platform/")) return forward(req, res);
  const isAsset = pathname.startsWith("/assets/");
  const file = isAsset ? path.join(assets, path.normalize(pathname.slice("/assets".length))) : "index.html";  // normalize: never above the folder
  try {
    const body = await readFile(file);
    res.writeHead(200, { "Content-Type": isAsset ? types[path.extname(file)] ?? "application/octet-stream" : "text/html; charset=utf-8",
      "Cache-Control": "no-store", "Content-Security-Policy": csp });
    res.end(body);
  } catch {
    res.writeHead(404).end();
  }
});
server.on("error", (e) => { console.error(e.message); process.exit(1); });
server.listen(port, "localhost", () => console.log(`App: http://localhost:${port}  (API: ${api.origin})`));
