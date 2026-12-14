// Builds the static demo into demo/dist/ (run on a host: `node build.mjs`).
//   MODELS_DIR   folder made by browser/prepare_models.py (default ../.build/models)
//   SAMPLES_DIR  folder made by browser/make_samples.py   (default ../.build/samples)
// Checks Cloudflare Pages' limits: every file at most 25 MiB, fewer than 20,000 files.
import * as esbuild from 'esbuild';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const DIST = path.join(HERE, 'dist');
const NM = path.join(HERE, 'node_modules');
const MODELS = process.env.MODELS_DIR || path.join(HERE, '.build', 'models');
const SAMPLES = process.env.SAMPLES_DIR || path.join(HERE, '.build', 'samples');
const MAX_FILE = 25 * 1024 * 1024, PART = 24 * 1024 * 1024, MAX_FILES = 20000;

const copy = (src, dst) => { fs.mkdirSync(path.dirname(dst), { recursive: true }); fs.copyFileSync(src, dst); };
const copyDir = (src, dst, filter = () => true) => {
  for (const f of fs.readdirSync(src)) {
    const s = path.join(src, f);
    if (fs.statSync(s).isDirectory()) copyDir(s, path.join(dst, f), filter);
    else if (filter(f)) copy(s, path.join(dst, f));
  }
};

fs.rmSync(DIST, { recursive: true, force: true });
fs.mkdirSync(DIST, { recursive: true });

// 1. page, worker and service worker
const common = { bundle: true, minify: true, sourcemap: false, target: ['chrome120', 'firefox128', 'safari17'], logLevel: 'warning' };
await esbuild.build({ ...common, entryPoints: [path.join(HERE, 'src/app.js')], outfile: path.join(DIST, 'app.js'), format: 'esm' });
await esbuild.build({ ...common, entryPoints: [path.join(HERE, 'src/lambda-worker.js')], outfile: path.join(DIST, 'lambda-worker.js'), format: 'esm' });
await esbuild.build({ ...common, entryPoints: [path.join(HERE, 'src/sw.js')], outfile: path.join(DIST, 'sw.js'), format: 'iife' });
for (const f of ['index.html', 'style.css']) copy(path.join(HERE, 'src', f), path.join(DIST, f));

// 2. onnxruntime-web: the CPU (WebAssembly) build, and the WebGPU build with its .wasm in parts
const ORT = path.join(NM, 'onnxruntime-web', 'dist');
for (const f of ['ort.wasm.min.mjs', 'ort-wasm-simd-threaded.mjs', 'ort-wasm-simd-threaded.wasm', 'ort.webgpu.min.mjs', 'ort-wasm-simd-threaded.asyncify.mjs'])
  copy(path.join(ORT, f), path.join(DIST, 'ort', f));
const parts = { webgpu: [] };
{
  const big = fs.readFileSync(path.join(ORT, 'ort-wasm-simd-threaded.asyncify.wasm'));
  for (let i = 0, o = 0; o < big.length; i++, o += PART) {
    const name = `ort/ort-wasm-simd-threaded.asyncify.wasm.part${i}`;
    fs.writeFileSync(path.join(DIST, name), big.subarray(o, o + PART));
    parts.webgpu.push(name);
  }
}
fs.writeFileSync(path.join(DIST, 'ort', 'parts.json'), JSON.stringify(parts));
for (const f of ['LICENSE', 'LICENSE.md', 'README.md']) {
  if (fs.existsSync(path.join(NM, 'onnxruntime-web', f))) { fs.copyFileSync(path.join(NM, 'onnxruntime-web', f), path.join(DIST, 'ort', 'LICENSE.txt')); break; }
}

// 3. Tesseract.js, self-hosted (cross-origin isolation blocks the default CDN files)
const TJS = path.join(NM, 'tesseract.js', 'dist');
// the core version tesseract.js asks for (7.x: it loads the relaxed-SIMD build where the browser has it)
const TCORE = [path.join(NM, 'tesseract.js', 'node_modules', 'tesseract.js-core'), path.join(NM, 'tesseract.js-core')].find((p) => fs.existsSync(p));
copy(path.join(TJS, 'tesseract.esm.min.js'), path.join(DIST, 'tesseract', 'tesseract.esm.min.js'));
copy(path.join(TJS, 'worker.min.js'), path.join(DIST, 'tesseract', 'worker.min.js'));
copyDir(TCORE, path.join(DIST, 'tesseract', 'core'), (f) => /^tesseract-core.*\.wasm\.js$/.test(f));
const lang = [path.join(NM, '@tesseract.js-data', 'eng', '4.0.0_best_int', 'eng.traineddata.gz'), path.join(HERE, '.build', 'eng.traineddata.gz')].find((p) => fs.existsSync(p));
if (lang) copy(lang, path.join(DIST, 'tesseract', 'lang', 'eng.traineddata.gz'));
else console.warn('warning: no eng.traineddata.gz; the Tesseract.js function will not start');

// 4. models and sample photos
copyDir(MODELS, path.join(DIST, 'models'), (f) => /\.(onnx|dict\.txt|classes\.json|chars)$/.test(f));
copyDir(SAMPLES, path.join(DIST, 'samples'));

// 4b. optional: the candidate's Rust core built with wasm-bindgen (`--target web`, out name vinread)
const WASM = process.env.WASM_DIR || path.join(HERE, '..', 'extract', 'vin', 'rs', 'pkg');
const features = { 'candidate-wasm': fs.existsSync(path.join(WASM, 'vinread.js')) };
if (features['candidate-wasm']) {
  for (const f of ['vinread.js', 'vinread_bg.wasm']) copy(path.join(WASM, f), path.join(DIST, 'wasm', f));
  console.log('included the WebAssembly handler from', WASM);
}
fs.writeFileSync(path.join(DIST, 'features.json'), JSON.stringify(features));

// 5. headers for Cloudflare Pages: cross-origin isolation (WebAssembly threads), fresh service worker
fs.writeFileSync(path.join(DIST, '_headers'), `/*
  Cross-Origin-Opener-Policy: same-origin
  Cross-Origin-Embedder-Policy: require-corp
  Cross-Origin-Resource-Policy: same-origin
  X-Content-Type-Options: nosniff
/sw.js
  Cache-Control: no-cache
/models/*
  Cache-Control: public, max-age=604800
/ort/*
  Cache-Control: public, max-age=604800
`);

// 6. Pages limits
const files = [];
const walk = (d) => { for (const f of fs.readdirSync(d)) { const p = path.join(d, f); fs.statSync(p).isDirectory() ? walk(p) : files.push([path.relative(DIST, p), fs.statSync(p).size]); } };
walk(DIST);
const tooBig = files.filter(([, s]) => s > MAX_FILE);
const total = files.reduce((a, [, s]) => a + s, 0);
fs.writeFileSync(path.join(DIST, 'build.json'), JSON.stringify({ built_at: new Date().toISOString(), files: files.length, total_bytes: total,
  largest: files.sort((a, b) => b[1] - a[1]).slice(0, 8) }, null, 1));
console.log(`dist: ${files.length} files, ${(total / 1048576).toFixed(1)} MiB; largest ${files[0][0]} ${(files[0][1] / 1048576).toFixed(1)} MiB`);
if (tooBig.length || files.length >= MAX_FILES) {
  console.error('Over the Cloudflare Pages limits:', tooBig, files.length);
  process.exit(1);
}
