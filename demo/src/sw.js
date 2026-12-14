// The fake API Gateway + Lambda: this service worker answers the page's `POST /ocr` (and
// `POST /fn/<name>/ocr`) with the same JSON as lambda/handler.py, so the page calls it exactly as it
// would call the real Lambda. A service worker cannot start Web Workers (no WebAssembly threads), so
// it hands each invocation to the calling tab, which keeps one execution environment (a Web Worker)
// per function, and returns the answer as an HTTP response.
import { fnFromPath } from './functions.js';

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));

self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url);
  if (u.origin !== self.location.origin || e.request.method !== 'POST') return;
  const fn = fnFromPath(u.pathname);
  if (fn) e.respondWith(handle(e, fn, u));
});

const json = (code, obj, extra = {}) => new Response(JSON.stringify(obj), {
  status: code, headers: { 'content-type': 'application/json', 'cache-control': 'no-store', ...extra } });

async function handle(e, fn, u) {
  const client = await self.clients.get(e.clientId);
  if (!client) return json(503, { message: 'The fake Lambda runs in the demo page: open the page, then call /ocr from it.' });
  const body = await e.request.arrayBuffer();
  const query = Object.fromEntries(u.searchParams);
  const t0 = Date.now();
  const ch = new MessageChannel();
  const answer = new Promise((resolve) => { ch.port1.onmessage = (m) => resolve(m.data); });
  client.postMessage({ type: 'lambda-invoke', fn, query, body, contentType: e.request.headers.get('content-type') }, [ch.port2, body]);
  const r = await answer;
  const ms = Date.now() - t0;
  return json(r.statusCode, r.body, {
    'x-fake-lambda-function': r.fn || fn,
    // like Lambda's REPORT line: time inside the function as the caller's gateway saw it
    'x-fake-lambda-duration-ms': String(ms),
  });
}
