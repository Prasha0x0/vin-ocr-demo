// Smoke test of the built demo in headless browsers (Playwright): the page starts, it is
// cross-origin isolated, the service worker answers POST /ocr with the Lambda's JSON (bench fields
// plus the output contract), a 12 MP photo is read and a 12,000 x 12,000 PNG answers `retake`
// (default function), every function answers, the boxes are drawn, Download CSV has the
// bench's header, and dist/ is within Cloudflare Pages' limits.
//   node tests/smoke.mjs [--browsers chromium,firefox] [--url http://...]   (default: serves dist/)
import { chromium, firefox, webkit } from 'playwright';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const arg = (k, d) => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : d; };
const BROWSERS = arg('--browsers', 'chromium').split(',');
const OUT = path.join(HERE, 'out'); fs.mkdirSync(OUT, { recursive: true });
let url = arg('--url'), server = null;
if (!url) {
  server = spawn(process.execPath, [path.join(HERE, 'serve.mjs'), path.join(HERE, '..', 'dist'), '8091'], { stdio: 'inherit' });
  await new Promise((r) => setTimeout(r, 800));
  url = 'http://127.0.0.1:8091/';
}
const CONTRACT = ['text', 'vin', 'kind', 'confidence', 'candidates', 'checksum_ok', 'orientation', 'status', 'reason'];
const BENCH = ['status', 'reasons', 'quality', 'items', 'vins', 'mean_conf', 'rotation', 'orig_size', 'timing', 'lambda', 'skipped_ocr', 'backend'];
const CSV_HEAD = 'photo,status,reasons,quality_verdict,sharpness,mean_luma,contrast,glare_frac,long_side,boxes,mean_conf,best_vin,vin_check_ok,total_s,handler_s,backend';
const fails = [], ok = (c, m) => { console.log(`${c ? 'PASS' : 'FAIL'} ${m}`); if (!c) fails.push(m); };

// A 12,000 x 12,000 grey RGB PNG (432 MB decoded, about 0.4 MB as a file), base64
let hugePngB64 = null;
function hugePng() {
  if (hugePngB64) return hugePngB64;
  const W = 12000, H = 12000, row = Buffer.alloc(1 + 3 * W, 128);
  row[0] = 0; // filter: none
  const chunk = (type, data) => {
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const td = Buffer.concat([Buffer.from(type, 'ascii'), data]);
    const crc = Buffer.alloc(4); crc.writeUInt32BE(zlib.crc32(td));
    return Buffer.concat([len, td, crc]);
  };
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(W, 0); ihdr.writeUInt32BE(H, 4); ihdr[8] = 8; ihdr[9] = 2;
  const idat = zlib.deflateSync(Buffer.concat(Array(H).fill(row)), { level: 9 });
  hugePngB64 = Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ihdr), chunk('IDAT', idat), chunk('IEND', Buffer.alloc(0))]).toString('base64');
  return hugePngB64;
}

// Pages limits on dist/
if (!arg('--url')) {
  const b = JSON.parse(fs.readFileSync(path.join(HERE, '..', 'dist', 'build.json'), 'utf8'));
  ok(b.files < 20000 && b.largest[0][1] <= 25 * 1024 * 1024, `dist within Pages limits: ${b.files} files, largest ${b.largest[0][0]} ${(b.largest[0][1] / 1048576).toFixed(1)} MiB`);
}

for (const name of BROWSERS) {
  const type = { chromium, firefox, webkit }[name];
  const browser = await type.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1500, height: 950 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); if (process.argv.includes('--verbose')) console.log(`   [console.${m.type()}] ${m.text().slice(0, 300)}`); });
  console.log(`\n== ${name} ${browser.version()}`);
  await page.goto(url);
  const ready = await page.evaluate(() => window.__demo.ready);
  ok(ready.controller, `${name}: service worker controls the page`);
  ok(ready.crossOriginIsolated, `${name}: cross-origin isolated (WebAssembly threads possible)`);
  ok(ready.samples > 0, `${name}: ${ready.samples} sample photos listed with credits`);
  const sample = 'vin_plate_006.jpg';
  // a raw POST /ocr from the page, as a client of the real API would send it
  const raw = await page.evaluate(async (s) => {
    const b = await (await fetch('samples/' + s)).blob();
    const r = await fetch('ocr?rotate=0&mode=color&max_side=0&min_score=0&kind=vin&gate=report', { method: 'POST', headers: { 'content-type': 'image/jpeg' }, body: b });
    return { status: r.status, fn: r.headers.get('x-fake-lambda-function'), body: await r.json() };
  }, sample);
  ok(raw.status === 200 && ['candidate', 'candidate-wasm', 'candidate-wasm-fast', 'candidate-wasm-mid'].includes(raw.fn), `${name}: POST /ocr answered by the fake Lambda (HTTP ${raw.status}, ${raw.body.message || ''})`);
  ok(CONTRACT.every((k) => k in raw.body), `${name}: contract fields present`);
  ok(BENCH.every((k) => k in raw.body), `${name}: bench fields present`);
  ok(raw.body.lambda && raw.body.lambda.cold === true && raw.body.lambda.init_s > 0, `${name}: first call is a cold start (init ${raw.body.lambda && raw.body.lambda.init_s} s)`);
  console.log(`   ${sample}: text=${raw.body.text} kind=${raw.body.kind} status=${raw.body.status} items=${raw.body.items.length} backend=${raw.body.backend}`);
  // large photos as raw POST /ocr bodies (no upload resize): a 12 MP phone-size JPEG must be read,
  // and an absurd 12,000 x 12,000 PNG must answer `retake` (decode budget) without killing the tab
  const big = await page.evaluate(async ([s, png64]) => {
    const post = async (b, type) => {
      const r = await fetch('ocr?rotate=0&mode=color&max_side=0&min_score=0&kind=vin&gate=report', { method: 'POST', headers: { 'content-type': type }, body: b });
      const j = await r.json();
      return { http: r.status, status: j.status, text: j.text, reason: j.reason || j.message || '', orig: j.orig_size };
    };
    const bm = await createImageBitmap(await (await fetch('samples/' + s)).blob());
    const c = new OffscreenCanvas(4032, 3024);
    c.getContext('2d').drawImage(bm, 0, 0, 4032, 3024);
    const jpg = await c.convertToBlob({ type: 'image/jpeg', quality: 0.92 });
    const mp12 = { ...(await post(jpg, 'image/jpeg')), bytes: jpg.size };
    const huge = await post(Uint8Array.from(atob(png64), (ch) => ch.charCodeAt(0)), 'image/png');
    const after = await post(await (await fetch('samples/' + s)).blob(), 'image/jpeg');
    return { mp12, huge, after };
  }, [sample, hugePng()]);
  console.log(`   12 MP JPEG (${big.mp12.bytes} bytes): ${JSON.stringify(big.mp12)}`);
  console.log(`   12000x12000 PNG: ${JSON.stringify(big.huge)}`);
  ok(big.mp12.http === 200 && Array.isArray(big.mp12.orig) && Math.max(...big.mp12.orig) === 2000 && !/too large/.test(big.mp12.reason),
    `${name}: 12 MP JPEG decoded (shrunk to ${big.mp12.orig}) and read: status ${big.mp12.status}, text ${big.mp12.text}`);
  ok(big.huge.http === 200 && big.huge.status === 'retake' && /too large/.test(big.huge.reason), `${name}: 12,000 x 12,000 PNG answers retake (${big.huge.reason.slice(0, 90)})`);
  ok(big.after.http === 200 && big.after.text === raw.body.text, `${name}: the function still answers after the oversized photo (text ${big.after.text})`);
  const fns = await page.evaluate(() => [...document.querySelectorAll('#be option')].map((o) => o.value));
  const def = await page.inputValue('#be');
  console.log(`   functions: ${fns.join(', ')}; default ${def}`);
  for (const fn of fns) {
    const t = Date.now();
    let r;
    try { r = await page.evaluate(([s, f]) => window.__demo.run(s, { be: f }), [sample, fn]); } catch (e) { r = { error: e.message }; }
    ok(!r.error && Array.isArray(r.items), `${name}: function ${fn} answers (${((Date.now() - t) / 1000).toFixed(1)} s): ${r.error || `text=${r.text} status=${r.status} boxes=${r.items.length}`}`);
  }
  // the UI path: click a sample in the gallery, wait for the answer, then the boxes on the canvas
  await page.selectOption('#be', def);
  await page.click('#gallery img[alt="vin_plate_010.jpg"]');
  await page.waitForSelector('#ansCard:not([hidden])', { timeout: 120000 });
  const drawn = await page.evaluate(() => { const c = document.getElementById('cv'); return c.width > 10 && !document.getElementById('stage').hidden; });
  ok(drawn, `${name}: photo with boxes drawn`);
  const panels = await page.evaluate(() => {
    const vis = (id) => !document.getElementById(id).hidden && document.getElementById(id).textContent.trim().length > 0;
    return { answer: vis('ansCard'), result: vis('statCard'), quality: vis('qCard'), lambda: vis('awsCard'), timing: vis('timing'),
      candidates: vis('vins'), history: vis('hist'), items: vis('items'), raw: document.getElementById('raw').textContent.includes('"lambda"') };
  });
  ok(Object.values(panels).every(Boolean), `${name}: answer, result, quality, Lambda, timing, candidates, history, text and raw JSON panels filled ${JSON.stringify(panels)}`);
  // the bench's options (rotate, preprocess, gate, sizes) apply to the JavaScript functions
  for (const [sel, val] of [['#be', 'rapid'], ['#rot', 'auto'], ['#mode', 'clahe'], ['#gate', 'enforce'], ['#up', '960'], ['#ms', '960']]) await page.selectOption(sel, val);
  const opt = await page.evaluate(() => window.__demo.run('vin_plate_010.jpg'));
  ok(opt.tried && Object.keys(opt.tried).length === 4 && opt.orig_size && Math.max(...opt.orig_size) <= 960, `${name}: rotate auto tries 4 angles, upload size 960 applied (${opt.orig_size}), status ${opt.status}`);
  for (const [sel, val] of [['#rot', '0'], ['#mode', 'color'], ['#gate', 'report'], ['#up', '1600'], ['#ms', '0']]) await page.selectOption(sel, val);
  ok((await page.textContent('#credit')).includes('Photo:'), `${name}: credit shown under the photo`);
  await page.screenshot({ path: path.join(OUT, `smoke-${name}.png`) });
  // batch + CSV
  await page.evaluate(() => window.__demo.runBatch(['vin_plate_010.jpg', 'vin_plate_011.jpg']));
  const csv = await page.evaluate(() => window.__demo.csv());
  ok(csv.split('\n')[0] === CSV_HEAD && csv.split('\n').length === 3, `${name}: Download CSV has the bench's header and one row per photo`);
  console.log('   ' + csv.split('\n')[1]);
  await page.screenshot({ path: path.join(OUT, `smoke-${name}-batch.png`) });
  ok(errors.length === 0, `${name}: no page errors${errors.length ? ': ' + errors.slice(0, 3).join(' | ') : ''}`);
  await browser.close();
}
server?.kill();
console.log(fails.length ? `\n${fails.length} FAILED` : '\nALL PASS');
process.exit(fails.length ? 1 : 0);
