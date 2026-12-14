// The demo page. It works like the photo check test bench of an existing HTTP OCR service: it shrinks the photo in the
// browser (upload size, JPEG 0.88), sends it with POST /ocr?rotate=..&mode=..., and shows the JSON
// answer. Here the answer comes from the service worker (sw.js), the stand-in for the Lambda.
import { FUNCTIONS, DEFAULT_FN, defaultFn } from './functions.js';
import { invoke } from './lambda-core.js';
import { toRGBA } from './engine/image.js';
import { bestVin, norm } from './engine/identify.js';

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const col = (s) => (s >= 0.9 ? '#1fb67a' : s >= 0.7 ? '#e3a008' : '#e5484d');
const badge = (s) => `<span class="badge ${esc(s)}">${esc(String(s).toUpperCase())}</span>`;
const BASE = new URL('./', location.href);
const H = [], B = [];
let DEFAULT = DEFAULT_FN; // the function behind POST /ocr (set from features.json at start)
let SAMPLES = [], cur = null, lastFile = null, view = null, hl = -1, busy = false, stopFlag = false, PARTS = null;

// ---------------------------------------------------------------- execution environments
const envs = {};
function execSettings() {
  const v = $('exec').value;
  return v === 'webgpu' ? { ep: 'webgpu', threads: 0 } : { ep: 'wasm', threads: v === 'wasm-1' ? 1 : 0 };
}
class WorkerEnv {
  constructor(fn, exec) {
    const cfg = FUNCTIONS[fn];
    this.fn = fn; this.cfg = cfg; this.n = 0; this.pending = new Map(); this.state = 'loading';
    this.w = new Worker(new URL('lambda-worker.js', BASE), { type: 'module' });
    const abs = (p) => new URL(p, BASE).href;
    const webgpu = exec.ep === 'webgpu';
    this.ready = new Promise((resolve, reject) => {
      this.w.onmessage = (e) => {
        const m = e.data;
        if (m.type === 'ready') { this.state = 'ready'; this.info = m; resolve(m); }
        else if (m.type === 'init-error') { this.state = 'failed'; reject(new Error(m.message)); }
        else if (m.type === 'result') { const p = this.pending.get(m.id); this.pending.delete(m.id); p({ statusCode: m.statusCode, body: m.body }); }
      };
      this.w.onerror = (e) => { this.state = 'failed'; reject(new Error(e.message || 'worker failed to start')); };
    });
    this.w.postMessage({ type: 'init', fn, engine: cfg.engine, settings: cfg.settings, models: cfg.models, ep: exec.ep, threads: exec.threads,
      urls: { det: cfg.det && abs(cfg.det), rec: cfg.rec && abs(cfg.rec), cls: cfg.cls && abs(cfg.cls), dict: cfg.dict && abs(cfg.dict),
        classes: cfg.classes && abs(cfg.classes), module: cfg.module && abs(cfg.module), wasm: cfg.wasm && abs(cfg.wasm), models: abs('models/') },
      ortUrl: abs(webgpu ? 'ort/ort.webgpu.min.mjs' : 'ort/ort.wasm.min.mjs'), wasmPaths: abs('ort/'),
      wasmParts: webgpu && PARTS && PARTS.webgpu ? PARTS.webgpu.map(abs) : null });
  }
  async invoke(body, query) {
    try { await this.ready; } catch (e) { return { statusCode: 500, body: { message: `the function failed to start: ${e.message}` } }; }
    const id = ++this.n;
    return new Promise((resolve) => { this.pending.set(id, resolve); this.w.postMessage({ type: 'invoke', id, body, query }, [body]); });
  }
}
class TesseractEnv {
  constructor() {
    this.fn = 'tesseract'; this.state = 'loading';
    this.st = { cold: true, init_s: 0, env: null };
    this.ready = (async () => {
      const t0 = performance.now();
      const mod = await import(new URL('tesseract/tesseract.esm.min.js', BASE).href);
      const T = mod.createWorker ? mod : mod.default;
      this.worker = await T.createWorker('eng', 1, { workerPath: new URL('tesseract/worker.min.js', BASE).href,
        corePath: new URL('tesseract/core/', BASE).href, langPath: new URL('tesseract/lang', BASE).href, workerBlobURL: false, gzip: true });
      this.st.init_s = (performance.now() - t0) / 1000;
      this.st.env = { fn: 'tesseract', ep: 'wasm', threads: 1, cross_origin_isolated: self.crossOriginIsolated };
      this.backend = 'browser tesseract.js 7 (eng, LSTM)';
      this.state = 'ready';
    })();
    this.ready.catch(() => { this.state = 'failed'; });
  }
  async run(img) {
    const c = document.createElement('canvas'); c.width = img.w; c.height = img.h;
    c.getContext('2d').putImageData(new ImageData(toRGBA(img), img.w, img.h), 0, 0);
    const t = performance.now();
    const { data } = await this.worker.recognize(c, {}, { blocks: true, text: false });
    const items = [];
    for (const b of data.blocks || []) for (const p of b.paragraphs || []) for (const l of p.lines || []) {
      const text = (l.text || '').trim(); if (!text) continue;
      const { x0, y0, x1, y1 } = l.bbox;
      items.push({ box: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], text, score: Math.round(l.confidence) / 100 });
    }
    return { items, timing: { ocr_ms: performance.now() - t } };
  }
  async invoke(body, query) {
    try { await this.ready; } catch (e) { return { statusCode: 500, body: { message: `the function failed to start: ${e && e.message ? e.message : String(e)}` } }; }
    return invoke(this.st, (img) => this.run(img), this.backend, body, query);
  }
}
function envKey(fn) { const x = execSettings(); return fn === 'tesseract' ? fn : `${fn}|${x.ep}|${x.threads}`; }
function getEnv(fn) {
  const k = envKey(fn);
  if (!envs[k]) envs[k] = fn === 'tesseract' ? new TesseractEnv() : new WorkerEnv(fn, execSettings());
  return envs[k];
}
// the service worker hands every POST /ocr to this tab
navigator.serviceWorker?.addEventListener('message', async (e) => {
  if (!e.data || e.data.type !== 'lambda-invoke') return;
  const port = e.ports[0];
  const fn = e.data.fn === 'default' ? DEFAULT : e.data.fn;
  if (!FUNCTIONS[fn]) { port.postMessage({ statusCode: 404, body: { message: `no function ${fn}` } }); return; }
  try { port.postMessage({ ...(await getEnv(fn).invoke(e.data.body, e.data.query)), fn }); }
  catch (err) { port.postMessage({ statusCode: 500, body: { message: String(err.message || err) } }); }
});

async function startServiceWorker() {
  if (!('serviceWorker' in navigator)) throw new Error('This browser has no service workers, which the demo needs.');
  await navigator.serviceWorker.register(new URL('sw.js', BASE), { scope: BASE.pathname });
  if (!navigator.serviceWorker.controller) {
    await new Promise((r) => navigator.serviceWorker.addEventListener('controllerchange', r, { once: true }));
  }
}

// ---------------------------------------------------------------- one call, exactly as to the real API
const opts = () => ({ rotate: $('rot').value, mode: $('mode').value, max_side: $('ms').value, min_score: $('minscore').value, kind: $('kind').value, gate: $('gate').value });
const endpoint = () => { const fn = $('be').value; return new URL(fn === DEFAULT ? 'ocr' : `fn/${fn}/ocr`, BASE); };
async function downscale(blob, side) {
  if (!side) return blob;
  let bm; try { bm = await createImageBitmap(blob); } catch (e) { return blob; }
  const s = Math.min(1, side / Math.max(bm.width, bm.height));
  if (s === 1) { bm.close(); return blob; }
  const c = document.createElement('canvas'); c.width = Math.round(bm.width * s); c.height = Math.round(bm.height * s);
  c.getContext('2d').drawImage(bm, 0, 0, c.width, c.height); bm.close();
  return new Promise((r) => c.toBlob(r, 'image/jpeg', 0.88));
}
async function analyse(src) { // src: {file, name} or a sample {url, name, ...}
  const o = opts(), fn = $('be').value, env = envs[envKey(fn)], coldBefore = !env;
  const t0 = performance.now();
  const blob = src.file instanceof Blob ? src.file : await (await fetch(src.url)).blob(), name = src.name;
  const t1 = performance.now();
  const sent = await downscale(blob, +$('up').value);
  const t2 = performance.now();
  const r = await fetch(endpoint() + '?' + new URLSearchParams(o), { method: 'POST', headers: { 'content-type': 'image/jpeg' }, body: sent });
  const t3 = performance.now();
  const d = await r.json().catch(() => ({ message: 'HTTP ' + r.status }));
  const t4 = performance.now();
  if (!r.ok) throw new Error(`${r.status} ${d.message || ''}`);
  const tm = d.timing, l = d.lambda || {};
  Object.assign(d, { name, sent, fn, src, wall_s: (t4 - t0) / 1000 });
  d.aws = { roundtrip_s: (t3 - t2) / 1000, payload_kb: Math.round(sent.size / 1024), cold_env: coldBefore,
    upload_note: `client: read ${(t1 - t0).toFixed(0)} ms, resize ${(t2 - t1).toFixed(0)} ms, parse ${(t4 - t3).toFixed(0)} ms`,
    report: { duration_ms: (tm.decode_s + tm.total_ocr_s) * 1000 + (tm.quality_ms || 0), init_ms: l.init_s ? l.init_s * 1000 : null, gateway_ms: +r.headers.get('x-fake-lambda-duration-ms') || null } };
  if (src.truth) d.truth = src.truth;
  return d;
}

// ---------------------------------------------------------------- single photo
function tab(n) { $('t1').classList.toggle('on', n === 1); $('t2').classList.toggle('on', n === 2); $('single').hidden = n !== 1; $('batch').hidden = n !== 2; }
$('t1').onclick = () => tab(1); $('t2').onclick = () => tab(2);
function current() { return lastFile ? { file: lastFile, name: lastFile.name } : cur; }
async function runSingle() {
  const src = current(); if (!src || busy) return;
  busy = true; $('go').disabled = $('runall').disabled = true; tab(1);
  $('msg').hidden = false;
  const env = envs[envKey($('be').value)];
  $('msg').textContent = env && env.state === 'ready' ? 'Reading the photo…' : 'Cold start: downloading and loading the models (first use only)…';
  try { const d = await analyse(src); await show(d); addHist(d); }
  catch (e) { $('msg').hidden = false; $('stage').hidden = true; $('msg').textContent = 'Error: ' + e.message; }
  finally { busy = false; $('go').disabled = $('runall').disabled = false; }
}
async function show(r) {
  view = r; hl = -1;
  try { view.bitmap = view.bitmap || await createImageBitmap(r.sent); } catch (e) { view.bitmap = null; }
  $('msg').hidden = !!view.bitmap; $('stage').hidden = !view.bitmap;
  if (!view.bitmap) $('msg').textContent = 'This photo type cannot be shown in this browser; the results are on the right.';
  draw();
  $('credit').innerHTML = r.src && r.src.credit ? creditHtml(r.src) : '';
  // the output contract
  $('ansCard').hidden = false;
  $('ans').innerHTML = (r.text ? `<div class="big">${esc(r.text)}</div>` : '<div class="mut">No identifier</div>') +
    `<div style="margin:6px 0">${badge(r.status)} <span class="tag">${esc(r.kind || 'none')}${r.kind_detail && r.kind_detail !== r.kind ? ' · ' + esc(r.kind_detail) : ''}</span></div>` +
    `<div class="kv"><span>reason</span><span>${esc(r.reason)}</span><span>confidence</span><span>${r.confidence}</span>` +
    `<span>checksum_ok</span><span>${r.checksum_ok === null ? 'n/a' : r.checksum_ok}</span><span>orientation</span><span>${r.orientation}&deg;</span>` +
    `<span>candidates</span><span>${r.candidates.length ? r.candidates.map(esc).join(', ') : '&ndash;'}</span>` + (r.method ? `<span>found by</span><span>${esc(r.method)}</span>` : '') + '</div>';
  $('statCard').hidden = false;
  $('stat').innerHTML = badge(r.bench_status) + (r.skipped_ocr ? ' <span class="mut">OCR skipped by gate</span>' : '') +
    '<ul style="margin:8px 0 0;padding-left:18px">' + (r.reasons.length ? r.reasons.map((x) => `<li>${esc(x)}</li>`).join('') : '<li class="ok">No issues found</li>') + '</ul>';
  const q = r.quality; $('qCard').hidden = !q;
  if (q) {
    const m = q.metrics, T = q.thresholds, mk = (l, v, bad) => `<span>${l}</span><span class="${bad ? 'warn' : ''}">${v}</span>`;
    $('qms').textContent = `(${q.ms} ms)`;
    $('qflags').innerHTML = q.flags.length ? q.flags.map((f) => `<div class="${f.level === 'retake' ? 'bad' : 'warn'}">&#9679; ${esc(f.reason)}</div>`).join('') : '<div class="ok">&#9679; All quality checks pass</div>';
    $('qm').innerHTML = mk('Sharpness (Laplacian var)', `${m.sharpness} <span class="mut">(min ${T.blur_lap})</span>`, m.sharpness < T.blur_lap) + mk('Sharp tiles', `${Math.round(m.sharp_tile_frac * 100)}%`, m.sharp_tile_frac < T.blur_tile_sharp) +
      mk('Directional ratio', m.motion_ratio, m.motion_ratio > T.motion_ratio) + mk('Mean brightness', m.mean_luma, m.mean_luma < T.dark_mean || m.mean_luma > T.bright_mean) +
      mk('Contrast (p95&minus;p5)', m.contrast, m.contrast < T.low_contrast) + mk('Glare (area / largest blob)', `${(m.glare_frac * 100).toFixed(1)}% / ${(m.glare_blob * 100).toFixed(1)}%`, m.glare_frac > T.glare_frac || m.glare_blob > T.glare_blob) +
      mk('Long side', m.long_side + ' px', m.long_side < T.min_side);
  }
  const v = $('vins'), rows = [];
  for (const x of r.vins) rows.push(`<div><span class="vin">${esc(x.vin)}</span> <span class="tag ${x.check_digit_ok ? 'ok' : 'warn'}">${x.check_digit_ok ? 'check digit OK' : 'check digit fails'}</span> <span class="mut small">17-char VIN</span></div>`);
  if (r.text && !r.vins.some((x) => x.vin === r.text)) rows.unshift(`<div><span class="vin">${esc(r.text)}</span> <span class="tag">${esc(r.kind_detail || r.kind)}</span></div>`);
  for (const c of r.candidates) if (!r.vins.some((x) => x.vin === c)) rows.push(`<div class="mut"><span class="vin" style="font-size:13px">${esc(c)}</span> <span class="small">other candidate</span></div>`);
  v.innerHTML = rows.length ? rows.join('') : '<span class="mut">No VIN, HIN or serial found.</span>';
  const t = r.timing, tr = Object.keys(r.tried || {}).length, K = (a, b) => `<span>${a}</span><span>${b}</span>`, em = t.engine_ms || {};
  $('timing').innerHTML = K('Total (browser)', r.wall_s.toFixed(2) + ' s') + K('OCR', t.ocr_s.toFixed(2) + ' s') + (tr ? K('All 4 rotations', t.total_ocr_s.toFixed(2) + ' s') : '') +
    (em.det_ms != null ? K('&nbsp; detect / classify / read', `${(em.det_ms / 1000).toFixed(2)} / ${(em.cls_ms / 1000 || 0).toFixed(2)} / ${(em.rec_ms / 1000 || 0).toFixed(2)} s`) : '') +
    K('Quality checks', (t.quality_ms ?? '–') + ' ms') + K('Decode', t.decode_s.toFixed(2) + ' s') + K('Image', `${r.orig_size.join('&times;')} &middot; ${r.aws.payload_kb} KB`) +
    K('Rotation used', r.rotation + '&deg;') + (tr ? Object.entries(r.tried).map(([k, x]) => K(`${k}&deg; tried`, `${x.n} boxes, ${x.chars} chars`)).join('') : '');
  awsPanel(r);
  const tc = $('truthCard'); tc.hidden = !r.truth;
  if (r.truth) {
    const g = norm(r.truth.text), f = g && r.items.some((i) => norm(i.text).includes(g)), exact = g && norm(r.text) === g;
    $('truth').innerHTML = `<div class="vin">${esc(r.truth.text)}</div><div class="mut">${esc(r.truth.kind)} · ${esc(r.truth.confidence)} · draft label</div>` +
      `<div class="${f ? 'ok' : 'bad'}">${f ? 'Found in OCR output' : 'Not found in OCR output'}</div><div class="${exact ? 'ok' : 'mut'}">${exact ? 'Answer is exactly right' : 'Answer is not an exact match'}</div>`;
  }
  $('n').textContent = `(${r.items.length})`;
  const L = $('items'); L.innerHTML = '';
  r.items.forEach((it, i) => {
    const d = document.createElement('div'); d.className = 'row' + (r.text && norm(it.text).includes(norm(r.text).slice(0, 6)) ? ' ans' : '');
    d.innerHTML = `<b>${esc(it.text)}</b><span class="sc" style="color:${col(it.score)}">${it.score.toFixed(2)}</span>`;
    d.onmouseenter = () => { hl = i; draw(); }; d.onmouseleave = () => { hl = -1; draw(); }; L.append(d);
  });
  const raw = { ...r }; for (const k of ['sent', 'src', 'bitmap', 'aws', 'truth', 'wall_s', 'name', 'fn']) delete raw[k];
  $('raw').textContent = JSON.stringify(raw, null, 1);
}
function awsPanel(r) {
  const c = $('awsCard'); c.hidden = !r.aws; if (!r.aws) return;
  const a = r.aws, p = a.report, l = r.lambda || {}, e = l.environment || {};
  const over = Math.max(0, a.roundtrip_s - p.duration_ms / 1000 - (p.init_ms || 0) / 1000);
  const mem = performance.memory ? Math.round(performance.memory.usedJSHeapSize / 1048576) + ' MB (page heap; the worker is separate)' : 'n/a in this browser';
  $('aws').innerHTML = `<span>Endpoint</span><span>POST ${esc(new URL(endpoint()).pathname)}</span><span>Start</span><span class="${l.cold ? 'warn' : 'ok'}">${l.cold ? 'cold' : 'warm'}</span>` +
    (p.init_ms ? `<span>Init (download + model load)</span><span>${(p.init_ms / 1000).toFixed(2)} s</span>` : '') +
    `<span>Handler</span><span>${(p.duration_ms / 1000).toFixed(2)} s</span><span>Round trip</span><span>${a.roundtrip_s.toFixed(2)} s</span>` +
    `<span>Service worker + messaging</span><span>${over.toFixed(2)} s</span>` +
    `<span>Runs on</span><span>${esc(e.ep || '')}${e.threads ? `, ${e.threads} thread${e.threads === 1 ? '' : 's'}` : ''}${e.cross_origin_isolated ? '' : ' (not cross-origin isolated)'}</span>` +
    (e.model_bytes ? `<span>Models</span><span>${(e.model_bytes / 1048576).toFixed(1)} MB, fetched in ${(e.model_download_ms / 1000).toFixed(2)} s</span>` : '') +
    `<span>Memory</span><span>${mem}</span><span>Payload</span><span>${a.payload_kb} KB</span><span>Backend</span><span>${esc(r.backend)}</span><span>Note</span><span>${a.upload_note}</span>`;
}
function draw() {
  const r = view, bm = r && r.bitmap; if (!bm) return;
  const rot = r.rotation || 0, sw = rot % 180 ? bm.height : bm.width, sh = rot % 180 ? bm.width : bm.height, c = $('cv'), x = c.getContext('2d');
  c.width = sw; c.height = sh; x.save(); x.translate(sw / 2, sh / 2); x.rotate(rot * Math.PI / 180); x.drawImage(bm, -bm.width / 2, -bm.height / 2); x.restore();
  const k = r.orig_size ? sw / r.orig_size[0] : 1, lw = Math.max(2, sw / 400), fs = Math.max(12, sw / 55);
  x.font = `600 ${fs}px system-ui`; x.textBaseline = 'bottom';
  const poly = (b) => { x.beginPath(); b.forEach(([px, py], j) => (j ? x.lineTo(px * k, py * k) : x.moveTo(px * k, py * k))); x.closePath(); };
  r.items.forEach((it, i) => {
    const cl = col(it.score); x.strokeStyle = cl; x.globalAlpha = hl < 0 || hl === i ? 1 : 0.25; x.lineWidth = hl === i ? lw * 2 : lw; poly(it.box); x.stroke();
    if ($('showtext').checked || hl === i) {
      const tx = Math.min(...it.box.map((p) => p[0])) * k, ty = Math.max(fs + 2, Math.min(...it.box.map((p) => p[1])) * k), w = x.measureText(it.text).width + 8;
      x.fillStyle = 'rgba(0,0,0,.75)'; x.fillRect(tx, ty - fs - 2, w, fs + 4); x.fillStyle = cl; x.fillText(it.text, tx + 4, ty);
    }
  });
  x.globalAlpha = 1;
  if (r.answer_box) { // the identifier the answer came from
    x.strokeStyle = getComputedStyle(document.body).getPropertyValue('--ans') || '#c026d3'; x.lineWidth = lw * 2.5; x.setLineDash([lw * 4, lw * 2]); poly(r.answer_box); x.stroke(); x.setLineDash([]);
    const b = r.answer_box, tx = Math.min(...b.map((p) => p[0])) * k, ty = Math.max(...b.map((p) => p[1])) * k + fs + 6, label = `${r.kind || 'answer'}: ${r.text}`;
    x.fillStyle = 'rgba(0,0,0,.8)'; x.fillRect(tx, ty - fs - 2, x.measureText(label).width + 8, fs + 4); x.fillStyle = '#f0abfc'; x.fillText(label, tx + 4, ty);
  }
  [...$('items').children].forEach((d, i) => d.classList.toggle('hl', i === hl));
}
$('cv').addEventListener('mousemove', (e) => {
  const r = view; if (!r || !r.bitmap) return;
  const c = $('cv'), b = c.getBoundingClientRect(), k = r.orig_size ? c.width / r.orig_size[0] : 1;
  const px = (e.clientX - b.left) * c.width / b.width / k, py = (e.clientY - b.top) * c.height / b.height / k;
  let f = -1;
  r.items.forEach((it, i) => { const xs = it.box.map((p) => p[0]), ys = it.box.map((p) => p[1]); if (px >= Math.min(...xs) && px <= Math.max(...xs) && py >= Math.min(...ys) && py <= Math.max(...ys)) f = i; });
  if (f !== hl) { hl = f; draw(); }
});
function addHist(r) {
  H.unshift(r); if (H.length > 12) H.pop();
  $('hist').innerHTML = '<span class="mut">image</span><span class="mut">function</span><span class="mut">status</span><span class="mut">total</span>' + H.map((h) =>
    `<span title="${esc(h.name)}">${esc(h.name.split('/').pop())}</span><span>${esc(h.fn)}</span><span class="${h.status === 'ok' ? 'ok' : h.status === 'retake' ? 'bad' : 'warn'}">${h.status}</span><span>${h.wall_s.toFixed(2)} s${h.lambda && h.lambda.cold ? ' cold' : ''}</span>`).join('');
}
$('clr').onclick = () => { H.length = 0; $('hist').innerHTML = ''; };

// ---------------------------------------------------------------- batch report
async function runBatch(srcs) {
  if (busy || !srcs.length) return;
  busy = true; stopFlag = false; tab(2); $('go').disabled = $('runall').disabled = true; $('stop').hidden = false;
  let i = 0;
  try {
    for (const s of srcs) {
      if (stopFlag) break;
      i++; $('bprog').textContent = `Running ${i} / ${srcs.length}…`;
      try { B.push(await analyse(s)); } catch (e) { B.push({ name: s.name, src: s, fn: $('be').value, error: e.message, status: 'error', bench_status: 'error', reasons: [e.message], items: [], vins: [], candidates: [], wall_s: 0 }); }
      renderBatch();
    }
    $('bprog').textContent = stopFlag ? `Stopped after ${i} of ${srcs.length}` : `Done: ${srcs.length} photos`;
  } finally { busy = false; $('go').disabled = $('runall').disabled = false; $('stop').hidden = true; }
}
const pct = (w, q) => (w.length ? w[Math.min(w.length - 1, Math.floor(q * (w.length - 1) + 0.5))].toFixed(2) + ' s' : '–'); // the bench's rule
function renderBatch() {
  $('bn').textContent = B.length ? `(${B.length})` : '';
  const c = { ok: 0, review: 0, retake: 0, error: 0 }; B.forEach((r) => { c[r.status] = (c[r.status] || 0) + 1; });
  const w = B.filter((r) => !r.error).map((r) => r.wall_s).sort((a, b) => a - b);
  const warm = B.filter((r) => !r.error && !(r.lambda && r.lambda.cold)).map((r) => r.wall_s).sort((a, b) => a - b);
  const valid = B.filter((r) => bestVin(r.vins) && bestVin(r.vins).check_digit_ok).length;
  const tr = B.filter((r) => r.truth && norm(r.truth.text)), exact = tr.filter((r) => norm(r.text) === norm(r.truth.text)).length;
  const wrongOk = tr.filter((r) => r.status === 'ok' && norm(r.text) !== norm(r.truth.text)).length;
  $('bsum').innerHTML = `<div>${badge('ok')} ${c.ok}</div><div>${badge('review')} ${c.review}</div><div>${badge('retake')} ${c.retake}</div>` + (c.error ? `<div class="bad">errors ${c.error}</div>` : '') +
    `<div>valid-check-digit VIN: <b>${valid}</b></div><div>latency p50 <b>${pct(w, 0.5)}</b> · p95 <b>${pct(w, 0.95)}</b> <span class="mut">(warm p50 ${pct(warm, 0.5)})</span></div>` +
    (tr.length ? `<div>answer exact <b>${exact}/${tr.length}</b> · confidently wrong <b>${wrongOk}</b> <span class="mut">(draft labels)</span></div>` : '');
  const rows = B.map((r, i) => {
    const q = (r.quality && r.quality.metrics) || {}, v = bestVin(r.vins), t = r.truth && norm(r.truth.text);
    return `<tr class="r" data-i="${i}"><td title="${esc(r.name)}">${esc(r.name.split('/').pop().slice(0, 30))}</td><td>${badge(r.status)}</td><td class="vin" style="font-size:12px">${esc(r.text || '')}</td><td>${esc(r.kind || '')}</td>` +
      `<td>${t ? (norm(r.text) === t ? '<span class="ok">exact</span>' : r.items.some((it) => norm(it.text).includes(t)) ? '<span class="warn">in text</span>' : '<span class="bad">no</span>') : ''}</td>` +
      `<td title="${esc((r.reasons || []).join('; '))}">${esc((r.reasons || []).join('; ').slice(0, 60))}</td><td>${q.sharpness ?? ''}</td><td>${q.mean_luma ?? ''}</td><td>${q.glare_frac != null ? (q.glare_frac * 100).toFixed(1) + '%' : ''}</td>` +
      `<td>${(r.items || []).length}</td><td>${r.mean_conf ?? ''}</td><td class="vin" style="font-size:12px">${v ? esc(v.vin) + (v.check_digit_ok ? ' ✓' : '') : ''}</td><td>${r.wall_s ? r.wall_s.toFixed(2) : ''}${r.lambda && r.lambda.cold ? ' <span class="warn small">cold</span>' : ''}</td></tr>`;
  }).join('');
  $('bt').innerHTML = '<tr><th>photo</th><th>status</th><th>answer</th><th>kind</th><th>truth</th><th>reasons</th><th>sharpness</th><th>brightness</th><th>glare</th><th>boxes</th><th>conf</th><th>best VIN</th><th>total s</th></tr>' + rows;
  $('bt').querySelectorAll('tr.r').forEach((tr2) => { tr2.onclick = () => { const r = B[+tr2.dataset.i]; if (r.error) return; tab(1); show(r); }; });
}
$('stop').onclick = () => { stopFlag = true; };
$('clrb').onclick = () => { if (busy) return; B.length = 0; renderBatch(); $('bprog').textContent = ''; };
const download = (text, name, type) => { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click(); };
// Download CSV: exactly the bench's columns, order, quoting and values (docs/BENCHMARK.md section 2)
export function csvText(rows) {
  const cols = ['photo', 'status', 'reasons', 'quality_verdict', 'sharpness', 'mean_luma', 'contrast', 'glare_frac', 'long_side', 'boxes', 'mean_conf', 'best_vin', 'vin_check_ok', 'total_s', 'handler_s', 'backend'];
  const q = (s) => '"' + String(s ?? '').replace(/"/g, '""') + '"';
  return [cols.join(',')].concat(rows.map((r) => {
    const m = (r.quality && r.quality.metrics) || {}, v = bestVin(r.vins);
    if (r.error) return [r.name, 'error', r.error, '', '', '', '', '', '', 0, '', '', '', 0, '', ''].map(q).join(',');
    return [r.name, r.bench_status, (r.reasons || []).join('; '), r.quality && r.quality.verdict, m.sharpness, m.mean_luma, m.contrast, m.glare_frac, m.long_side, (r.items || []).length, r.mean_conf,
      v && v.vin, v && v.check_digit_ok, r.wall_s, r.timing && (r.timing.decode_s + r.timing.total_ocr_s).toFixed(3), r.backend].map(q).join(',');
  })).join('\n');
}
$('csv').onclick = () => download(csvText(B), 'photo_check_report.csv', 'text/csv');
$('json').onclick = () => download(JSON.stringify(B.map((r) => { const o = { ...r }; for (const k of ['sent', 'src', 'bitmap']) delete o[k]; return o; }), null, 1), 'vin_ocr_demo_report.json', 'application/json');
$('runall').onclick = () => runBatch(SAMPLES);

// ---------------------------------------------------------------- samples and wiring
function creditHtml(s) {
  const c = s.credit;
  return `Photo: <a href="${esc(c.source_url)}" target="_blank" rel="noopener">${esc(c.title || s.name)}</a>` + (c.author ? ` by ${esc(c.author)}` : '') + `, ${esc(c.license)}`;
}
async function loadSamples() {
  SAMPLES = (await (await fetch(new URL('samples/samples.json', BASE))).json()).map((s) => ({ ...s, url: new URL(s.file, new URL('samples/', BASE)).href, thumb: new URL(s.thumb, new URL('samples/', BASE)).href }));
  const g = $('gallery');
  for (const s of SAMPLES) {
    const f = document.createElement('figure');
    f.title = `${s.name}\n${s.credit.title || ''}\n${s.credit.author ? 'by ' + s.credit.author + ', ' : ''}${s.credit.license}`;
    f.innerHTML = `<img loading="lazy" src="${esc(s.thumb)}" alt="${esc(s.name)}"><figcaption>${esc(s.credit.license)}</figcaption>`;
    f.onclick = () => { [...g.children].forEach((c) => c.classList.remove('sel')); f.classList.add('sel'); lastFile = null; cur = s; runSingle(); };
    g.append(f);
  }
}
function take(fs) {
  fs = fs.filter((f) => f.type.startsWith('image/') || /\.(heic|heif)$/i.test(f.name)); if (!fs.length) return;
  if (fs.length > 1) runBatch(fs.map((f) => ({ file: f, name: f.name })));
  else { lastFile = fs[0]; cur = null; [...$('gallery').children].forEach((c) => c.classList.remove('sel')); runSingle(); }
}
$('go').onclick = runSingle; $('showtext').onchange = draw;
['be', 'exec', 'rot', 'mode', 'ms', 'up', 'kind', 'gate', 'minscore'].forEach((i) => { $(i).onchange = () => { showEndpoint(); if (current()) runSingle(); }; });
$('pick').onclick = (e) => { e.preventDefault(); $('file').click(); };
$('file').onchange = (e) => { take([...e.target.files]); e.target.value = ''; };
['dragover', 'dragenter'].forEach((t) => $('drop').addEventListener(t, (e) => { e.preventDefault(); $('drop').classList.add('hot'); }));
['dragleave', 'drop'].forEach((t) => $('drop').addEventListener(t, (e) => { e.preventDefault(); $('drop').classList.remove('hot'); }));
$('drop').addEventListener('drop', (e) => take([...e.dataTransfer.files]));
$('more').onclick = (e) => { e.preventDefault(); $('aboutMore').hidden = !$('aboutMore').hidden; };
function showEndpoint() {
  const x = execSettings();
  $('ep').textContent = `Endpoint: POST ${new URL(endpoint()).pathname} (service worker, fake Lambda) · function: ${FUNCTIONS[$('be').value].label}` +
    ($('be').value === 'tesseract' ? '' : ` · ${x.ep === 'webgpu' ? 'WebGPU' : x.threads === 1 ? '1 thread' : 'WebAssembly threads'}`) +
    (self.crossOriginIsolated ? '' : ' · not cross-origin isolated: 1 thread only');
}

for (const [k, f] of Object.entries(FUNCTIONS)) if (!f.optional) $('be').add(new Option(f.label, k));
// optional functions (a WebAssembly handler module) appear only when their files were deployed
// (build.mjs writes features.json: which optional modules it copied)
const optionalFns = (async () => {
  let feats = {};
  try { feats = await (await fetch(new URL('features.json', BASE))).json(); } catch (e) { /* none */ }
  const opt = Object.entries(FUNCTIONS).filter(([k, f]) => f.optional && feats[f.requires || k]);
  opt.forEach(([k, f], i) => $('be').add(new Option(f.label, k), i));
  DEFAULT = defaultFn(feats); // the Rust core when it is there
  $('be').value = DEFAULT;
  showEndpoint();
})();
const params = new URLSearchParams(location.search);
if (params.get('fn') && FUNCTIONS[params.get('fn')]) optionalFns.then(() => { $('be').value = params.get('fn'); showEndpoint(); });
if (params.get('exec')) $('exec').value = params.get('exec');
if (!('gpu' in navigator)) $('exec').querySelector('option[value=webgpu]').disabled = true;

// A small API for the automated tests (demo/tests/): the same path as a click
window.__demo = {
  ready: (async () => {
    try { PARTS = await (await fetch(new URL('ort/parts.json', BASE))).json(); } catch (e) { PARTS = null; }
    if (PARTS && !PARTS.webgpu) $('exec').querySelector('option[value=webgpu]').disabled = true;
    showEndpoint();
    await startServiceWorker();
    await loadSamples();
    await optionalFns;
    return { crossOriginIsolated: self.crossOriginIsolated, samples: SAMPLES.length, controller: !!navigator.serviceWorker.controller };
  })(),
  samples: () => SAMPLES.map((s) => s.name),
  async run(name, settings = {}) {
    for (const [k, v] of Object.entries(settings)) $(k).value = v;
    const s = SAMPLES.find((x) => x.name === name) || { url: name, name };
    const d = await analyse(s);
    const out = { ...d }; for (const k of ['sent', 'src', 'bitmap']) delete out[k];
    return out;
  },
  async show(name) { cur = SAMPLES.find((x) => x.name === name); lastFile = null; await runSingle(); return view && { text: view.text, status: view.status }; },
  csv: () => csvText(B), runAll: () => runBatch(SAMPLES), batch: () => B.length,
  async runBatch(names) { while (busy) await new Promise((r) => setTimeout(r, 100)); return runBatch(SAMPLES.filter((s) => names.includes(s.name))); },
};
window.__demo.ready.catch((e) => { $('msg').textContent = 'The demo cannot start: ' + e.message; });
