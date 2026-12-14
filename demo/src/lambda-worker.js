// One fake-Lambda execution environment for an ONNX engine (a module Web Worker).
// Init (like Lambda's Init phase): load onnxruntime-web and the models, once.
// Invoke: one photo at a time, answered with the same JSON as lambda/handler.py.
import { PPOCR } from './engine/ppocr.js';
import { CandidateReader } from './engine/candidate.js';
import { invoke, decodeToBGR } from './lambda-core.js';
import { quality, DEFAULT_THRESHOLDS } from './engine/quality.js';

const state = { cold: true, init_s: 0, env: null };
let engine = null, backend = '', queue = Promise.resolve();

async function fetchBytes(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return new Uint8Array(await r.arrayBuffer());
}

// A whole Lambda handler compiled to WebAssembly: the candidate's Rust core (extract/vin/rs/wasm,
// wasm-bindgen). Rust does decode, pre- and post-processing and the rules; the models run here in
// onnxruntime-web, through `run(model, dims, data) -> Promise<{dims, data}>` (model = the tag of an
// ONNX file in models/). Interface: `setup(run, recChars, fastChars)`, then
// `await analyse(bytes, paramsJson)` -> the Lambda's answer JSON. Only `lambda` is added here.
let wasmHandler = null;
async function initWasmHandler(m) {
  const t0 = performance.now();
  const ort = await import(m.ortUrl);
  ort.env.wasm.wasmPaths = m.wasmPaths;
  ort.env.wasm.numThreads = m.threads;
  const mod = await import(m.urls.module);
  await mod.default({ module_or_path: m.urls.wasm });
  const st = m.settings || {};
  const base = new URL(m.urls.models), eps = m.ep === 'webgpu' ? ['webgpu'] : ['wasm'];
  const names = (mod.models ? Array.from(mod.models()) : ['det_v6tiny', 'det_v6small', 'rec_v6small', 'rec_v6tiny']).filter(Boolean);
  const sessions = {};
  let bytes = 0;
  await Promise.all(names.map(async (n) => {
    const b = await fetchBytes(new URL(`${n}.onnx`, base));
    bytes += b.byteLength;
    sessions[n] = await ort.InferenceSession.create(b, { executionProviders: eps, graphOptimizationLevel: 'all' });
  }));
  const run = async (name, dims, data) => {
    const s = sessions[name];
    if (!s) throw new Error(`no model ${name}`);
    const out = await s.run({ [s.inputNames[0]]: new ort.Tensor('float32', data instanceof Float32Array ? data : new Float32Array(data), Array.from(dims)) });
    const t = out[s.outputNames[0]];
    return { dims: Array.from(t.dims), data: t.data };
  };
  const text = async (n) => (n ? new TextDecoder().decode(await fetchBytes(new URL(`${n}.chars`, base))) : '');
  // models() lists det, det2, rec, fast (fast may be ""); the class lists are the .chars files
  const listed = mod.models ? Array.from(mod.models()) : [];
  const rec = st.rec || listed[2] || 'rec_v6small', fast = st.rec_fast ?? (listed[3] || '');
  // the tier, as a Lambda MemorySize (functions.js settings.memory_mb; 0 = the full tier)
  mod.setup(run, await text(rec), await text(fast), st.memory_mb || 0);
  const tier = mod.tier ? mod.tier() : 'full';
  wasmHandler = mod;
  state.init_s = (performance.now() - t0) / 1000;
  const threads = ort.env.wasm.numThreads;
  backend = `browser ${m.models}, ${tier} tier (Rust core as WebAssembly; onnxruntime-web ${ort.env.versions?.web || ''} ${m.ep}${m.ep === 'wasm' ? `, ${threads} thread${threads === 1 ? '' : 's'}` : ''})`;
  state.env = { fn: m.fn, ep: m.ep, threads, cross_origin_isolated: self.crossOriginIsolated, ort: ort.env.versions?.web, models: names, model_bytes: bytes, tier };
  return { init_s: state.init_s, backend, env: state.env };
}
async function invokeWasmHandler(body, query) {
  const cold = state.cold, t0 = performance.now();
  state.cold = false;
  try {
    const r = JSON.parse(await wasmHandler.analyse(new Uint8Array(body), JSON.stringify(query)));
    if (r.message && !r.status) return { statusCode: 400, body: r };
    r.backend = backend;
    // The page's own fields around the core's answer: the box of the answer, the bench status, and
    // the bench page's quality metrics (the core reports only the long side; computed here, in JS)
    if (!r.answer_box && Array.isArray(r.box) && r.box.length) r.answer_box = r.box;
    r.bench_status = r.bench_status || r.status;
    r.rotation = 0; // the core turns single lines (orientation), never the whole photo; boxes are in the photo's frame
    // Only for a photo the core could decode (orig_size > 0): a photo over the core's decode budget
    // is not decoded here either. Over 50 MP the metrics use a copy shrunk to 50 MP.
    const [ow, oh] = Array.isArray(r.orig_size) ? r.orig_size : [0, 0];
    if (ow > 0 && oh > 0 && (!r.quality || !r.quality.metrics || r.quality.metrics.sharpness == null)) {
      try {
        const { img } = await decodeToBGR(body, 50e6);
        const q = quality(img, DEFAULT_THRESHOLDS);
        r.quality = { ...q, thresholds: DEFAULT_THRESHOLDS, note: 'computed by the page, not by the core' };
        r.timing = { ...(r.timing || {}), quality_ms: q.ms };
      } catch (e) { /* keep the core's */ }
    }
    r.lambda = { ...(r.lambda || {}), cold, init_s: cold ? Math.round(state.init_s * 1000) / 1000 : null,
      handler_ms: Math.round(performance.now() - t0), environment: state.env };
    return { statusCode: 200, body: r };
  } catch (e) {
    return { statusCode: 400, body: { message: `${e.name || 'Error'}: ${e.message || e}` } };
  }
}

async function init(m) {
  if (m.engine === 'wasm-handler') return initWasmHandler(m);
  const t0 = performance.now();
  const ort = await import(m.ortUrl);
  ort.env.wasm.wasmPaths = m.wasmPaths;
  ort.env.wasm.numThreads = m.threads;
  if (m.wasmParts) { // a .wasm over Pages' 25 MiB file limit, served in parts
    const parts = await Promise.all(m.wasmParts.map(fetchBytes));
    const all = new Uint8Array(parts.reduce((a, p) => a + p.length, 0));
    let o = 0; for (const p of parts) { all.set(p, o); o += p.length; }
    ort.env.wasm.wasmBinary = all.buffer;
  }
  const eps = m.ep === 'webgpu' ? ['webgpu'] : ['wasm'];
  // the engine module is chosen by the function's configuration (functions.js)
  if (m.engine === 'candidate') {
    const reader = await CandidateReader.create(ort, m.urls, { executionProviders: eps }, m.settings || {}, fetchBytes);
    engine = { info: reader.info, run: (img) => reader.read(img) };
  } else {
    engine = await PPOCR.create(ort, m.urls, { executionProviders: eps }, undefined, fetchBytes);
  }
  state.init_s = (performance.now() - t0) / 1000;
  const threads = ort.env.wasm.numThreads;
  backend = `browser ${m.models} (onnxruntime-web ${ort.env.versions?.web || ''} ${m.ep}${m.ep === 'wasm' ? `, ${threads} thread${threads === 1 ? '' : 's'}` : ''})`;
  state.env = { fn: m.fn, ep: m.ep, threads, cross_origin_isolated: self.crossOriginIsolated, ort: ort.env.versions?.web,
    model_bytes: engine.info.model_bytes, model_download_ms: Math.round(engine.info.download_ms), session_ms: Math.round(engine.info.session_ms) };
  return { init_s: state.init_s, backend, env: state.env };
}

self.onmessage = (e) => {
  const m = e.data;
  queue = queue.then(async () => {
    if (m.type === 'init') {
      try { self.postMessage({ type: 'ready', ...(await init(m)) }); } catch (err) { self.postMessage({ type: 'init-error', message: String(err.message || err) }); }
    } else if (m.type === 'invoke') {
      const res = wasmHandler ? await invokeWasmHandler(m.body, m.query) : await invoke(state, (img) => engine.run(img), backend, m.body, m.query);
      self.postMessage({ type: 'result', id: m.id, ...res });
    }
  });
};
