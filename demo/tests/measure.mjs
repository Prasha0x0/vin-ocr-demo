// Test B measurements: the demo's in-browser OCR on a list of photos, in a fresh headless browser.
// Records download size, first-photo time (page load + cold start + first photo), warm time per
// photo, tab memory (renderer process RSS and peak, Chromium), determinism (each photo read
// `--repeat` times) and every answer. browser/write_runs.py turns the output into runs.
//   node tests/measure.mjs --fn rapid --exec wasm-auto --photos <list.txt> --out <file.jsonl>
//        [--repeat 2] [--browser chromium|firefox] [--url http://...] [--gpu]
import { chromium, firefox } from 'playwright';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d; };
const FN = arg('--fn', 'rapid'), EXEC = arg('--exec', 'wasm-auto'), REPEAT = +arg('--repeat', '2'), BROWSER = arg('--browser', 'chromium');
const OUT = arg('--out', path.join(HERE, 'out', `measure-${FN}-${EXEC}-${BROWSER}.jsonl`));
const PORT = 8100 + Math.floor(Math.random() * 800);
const photos = fs.readFileSync(arg('--photos'), 'utf8').split('\n').map((s) => s.trim()).filter(Boolean);
fs.mkdirSync(path.dirname(OUT), { recursive: true });
const out = fs.createWriteStream(OUT);
const write = (o) => out.write(JSON.stringify(o) + '\n');

let url = arg('--url'), server = null;
if (!url) {
  server = spawn(process.execPath, [path.join(HERE, 'serve.mjs'), path.join(HERE, '..', 'dist'), String(PORT), arg('--photo-dir', path.join(HERE, '..', '..', 'data', 'vin', 'web'))], { stdio: 'ignore' });
  await new Promise((r) => setTimeout(r, 700));
  url = `http://127.0.0.1:${PORT}/`;
}
const gpuArgs = ['--enable-unsafe-webgpu', '--enable-features=Vulkan,WebGPU', '--use-angle=vulkan', '--ignore-gpu-blocklist'];
const browser = await (BROWSER === 'firefox' ? firefox : chromium).launch({ headless: true, args: BROWSER === 'chromium' && (process.argv.includes('--gpu') || EXEC === 'webgpu') ? gpuArgs : [] });
const context = await browser.newContext({ viewport: { width: 1400, height: 900 } });
let bytes = 0, files = 0;
const counted = new Set();
context.on('requestfinished', async (req) => {
  try {
    const u = new URL(req.url());
    if (u.pathname.includes('/samples/') || u.pathname.includes('/testphotos/') || /\/ocr$/.test(u.pathname) || counted.has(req)) return;
    counted.add(req);
    const resp = await req.response();
    if (resp && resp.fromServiceWorker()) return;
    const s = await req.sizes();
    bytes += s.responseBodySize + s.responseHeadersSize; files++;
  } catch (e) { /* ignore */ }
});
const page = await context.newPage();
const cdp = BROWSER === 'chromium' ? await browser.newBrowserCDPSession() : null;
async function tabMemory() { // renderer processes of this browser (the page, its workers and service worker)
  if (!cdp) return null;
  const { processInfo } = await cdp.send('SystemInfo.getProcessInfo');
  let rss = 0, hwm = 0, gpu = 0;
  for (const p of processInfo) {
    let st = '';
    try { st = fs.readFileSync(`/proc/${p.id}/status`, 'utf8'); } catch (e) { continue; }
    const kb = (k) => +((st.match(new RegExp(`${k}:\\s+(\\d+)`)) || [0, 0])[1]);
    if (p.type === 'renderer') { rss += kb('VmRSS'); hwm = Math.max(hwm, kb('VmHWM')); }
    if (p.type === 'GPU' || p.type === 'gpu-process') gpu = kb('VmRSS');
  }
  return { rss_mb: Math.round(rss / 1024), peak_mb: Math.round(hwm / 1024), gpu_mb: Math.round(gpu / 1024) };
}

const t0 = Date.now();
await page.goto(`${url}?fn=${FN}&exec=${EXEC}`);
const ready = await page.evaluate(() => window.__demo.ready);
const pageReady = Date.now() - t0;
const env = await page.evaluate(async () => {
  let adapter = null;
  try { const a = await navigator.gpu?.requestAdapter(); if (a) adapter = { vendor: a.info?.vendor, architecture: a.info?.architecture, description: a.info?.description, fallback: a.info?.isFallbackAdapter ?? a.isFallbackAdapter }; } catch (e) { adapter = String(e); }
  return { ua: navigator.userAgent, cores: navigator.hardwareConcurrency, gpu: 'gpu' in navigator, gpu_adapter: adapter, coi: self.crossOriginIsolated };
});
let first = null, peak = 0, n = 0;
const answers = {};
for (let rep = 0; rep < REPEAT; rep++) {
  for (const name of photos) {
    let r;
    // photos come from data/vin/web through the test server's /testphotos/ (not all are in the demo)
    // --up: the bench's upload size (1600 by default; 0 = the original file, as a native reader gets it)
    try { r = await page.evaluate(([nm, fn, ex, up]) => window.__demo.run(nm, { be: fn, exec: ex, up, rot: '0', mode: 'color', ms: '0', minscore: '0', kind: 'vin', gate: 'report' }), ['testphotos/' + name, FN, EXEC, arg('--up', '1600')]); }
    catch (e) { r = { error: String(e.message || e).split('\n')[0], items: [], vins: [] }; }
    if (first === null) first = Date.now() - t0;
    const mem = await tabMemory();
    if (mem) peak = Math.max(peak, mem.peak_mb);
    const t = r.timing || {};
    const key = JSON.stringify((r.items || []).map((i) => [i.text, i.score, i.box]));
    const deterministic = rep === 0 ? null : answers[name] === key;
    if (rep === 0) answers[name] = key;
    write({ photo: name, repeat: rep, cold: !!(r.lambda && r.lambda.cold), error: r.error || null,
      wall_ms: r.wall_s != null ? Math.round(r.wall_s * 1000) : null, roundtrip_ms: r.aws ? Math.round(r.aws.roundtrip_s * 1000) : null,
      handler_ms: t.decode_s != null ? Math.round((t.decode_s + t.total_ocr_s) * 1000 + (t.quality_ms || 0)) : null,
      engine_ms: t.engine_ms || null, init_ms: r.lambda && r.lambda.init_s ? Math.round(r.lambda.init_s * 1000) : null,
      text: r.text ?? '', vin: r.vin ?? '', kind: r.kind ?? '', kind_detail: r.kind_detail ?? '', confidence: r.confidence ?? 0,
      candidates: r.candidates || [], checksum_ok: r.checksum_ok ?? null, orientation: r.orientation ?? 0, status: r.error ? 'error' : r.status,
      reason: r.reason ?? r.error ?? '', bench_status: r.bench_status, reasons: r.reasons, vins: r.vins || [],
      texts: (r.items || []).map((i) => [i.text, i.score]), boxes: (r.items || []).length, mean_conf: r.mean_conf ?? null,
      orig_size: r.orig_size, backend: r.backend, deterministic, mem, environment: r.lambda && r.lambda.environment });
    n++;
    process.stdout.write(`${rep}:${n} ${name} ${r.error ? 'ERROR ' + r.error : `${r.status} ${r.text || '-'} ${r.wall_s && r.wall_s.toFixed(2)} s`}\n`);
  }
}
let uaMem = null;
try { uaMem = await page.evaluate(() => Promise.race([performance.measureUserAgentSpecificMemory().then((m) => Math.round(m.bytes / 1048576)), new Promise((r) => setTimeout(() => r(null), 25000))])); } catch (e) { uaMem = null; }
const meta = { meta: true, fn: FN, exec: EXEC, upload_size: +arg('--up', '1600'), browser:BROWSER, version: browser.version(), ...env, ready, page_ready_ms: pageReady, first_photo_ms: first,
  download_bytes: bytes, download_files: files, tab_peak_mb: peak || null, ua_specific_memory_mb: uaMem, photos: photos.length, repeat: REPEAT,
  host_cores: (await import('node:os')).cpus().length, finished_at: new Date().toISOString() };
write(meta);
console.log(JSON.stringify(meta));
out.end();
await browser.close();
server?.kill();
