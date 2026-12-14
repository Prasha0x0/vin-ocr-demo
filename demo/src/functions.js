// The fake Lambda functions the service worker serves. Each one is like a Lambda function with its
// own configuration; the page starts one "execution environment" per function on first use (a
// cold start: download + model load), then keeps it warm.
//   POST /ocr            -> the default function (candidate-wasm when built, else candidate)
//   POST /fn/<name>/ocr  -> any function below
export const FUNCTIONS = {
  candidate: {
    label: 'Candidate reader (PP-OCRv6 tiny det + slim small rec, identifier rules)', engine: 'candidate',
    models: 'candidate: PP-OCRv6 tiny det + PP-OCRv6 small rec (71 classes)',
    det: 'models/det_v6tiny.onnx', rec: 'models/rec_v6small.onnx', classes: 'models/rec_v6small.classes.json',
    settings: {}, // extract/vin/reader.py settings by name (det_side, clahe_pass, ok_policy, ...); {} = its defaults
  },
  rapid: {
    label: 'PP-OCRv6 small (RapidOCR 3.10 default models)', engine: 'ppocr', models: 'PP-OCRv6 small det/rec + v2.0 cls',
    det: 'models/PP-OCRv6_det_small.onnx', rec: 'models/PP-OCRv6_rec_small.onnx',
    dict: 'models/PP-OCRv6_rec_small.onnx.dict.txt', cls: 'models/ch_ppocr_mobile_v2.0_cls_mobile.onnx',
  },
  'rapid-v4': {
    label: 'PP-OCRv4 mobile (the reference service\'s models)', engine: 'ppocr', models: 'PP-OCRv4 mobile det/rec + v2.0 cls',
    det: 'models/ch_PP-OCRv4_det_mobile.onnx', rec: 'models/ch_PP-OCRv4_rec_mobile.onnx',
    dict: 'models/ch_PP-OCRv4_rec_mobile.onnx.dict.txt', cls: 'models/ch_ppocr_mobile_v2.0_cls_mobile.onnx',
  },
  tesseract: { label: 'Tesseract.js 7 (LSTM, eng)', engine: 'tesseract', models: 'tessdata eng' },
  // The candidate's Rust core (extract/vin/rs/, tract backend) built for wasm32 with wasm-bindgen:
  // the whole handler in one module, `analyse(bytes, paramsJson) -> json`. Listed only when the
  // build put its files in dist/wasm/ (the page checks that `module` exists).
  // settings.memory_mb chooses the core's tier as a Lambda MemorySize does (0 = full: retry and
  // zoom of weak answers; 1,024 = mid; 512 = lite + retry). The browser has no time limit, so the
  // lite tier runs without its work guard. The default (POST /ocr) is the lite tier with retry:
  // on the dev web photos in Chromium it read as well as the full tier with a shorter slow tail
  // (README.md); the full tier is the "best quality" choice.
  'candidate-wasm-fast': {
    label: 'Candidate reader, Rust core as WebAssembly, fast (lite tier + retry)', engine: 'wasm-handler', optional: true, requires: 'candidate-wasm',
    models: 'candidate Rust core', module: 'wasm/vinread.js', wasm: 'wasm/vinread_bg.wasm', settings: { memory_mb: 512 },
  },
  'candidate-wasm': {
    label: 'Candidate reader, Rust core as WebAssembly, best quality (full tier: retry and zoom)', engine: 'wasm-handler', optional: true,
    models: 'candidate Rust core', module: 'wasm/vinread.js', wasm: 'wasm/vinread_bg.wasm', settings: { memory_mb: 0 },
  },
  'candidate-wasm-mid': {
    label: 'Candidate reader, Rust core as WebAssembly, balanced (mid tier)', engine: 'wasm-handler', optional: true, requires: 'candidate-wasm',
    models: 'candidate Rust core', module: 'wasm/vinread.js', wasm: 'wasm/vinread_bg.wasm', settings: { memory_mb: 1024 },
  },
};
// POST /ocr: the candidate's Rust core when the build includes it, else the JavaScript candidate
export const DEFAULT_FN = 'candidate';
export const PREFERRED_FN = 'candidate-wasm-fast';
export const defaultFn = (features) => (features && features[FUNCTIONS[PREFERRED_FN].requires || PREFERRED_FN] ? PREFERRED_FN : DEFAULT_FN);

// '/ocr' -> 'default' (the page resolves it with defaultFn), '/fn/<name>/ocr' -> name
export function fnFromPath(pathname) {
  const m = pathname.match(/\/(?:fn\/([a-z0-9-]+)\/)?ocr$/);
  if (!m) return null;
  return m[1] || 'default';
}
