// What one execution environment does per invocation, shared by the Web Worker (ONNX engines)
// and the main-thread environment (Tesseract.js): decode the request body, run the handler,
// add the "lambda" block, and answer like API Gateway (statusCode + JSON body).
import { fromRGBA } from './engine/image.js';
import { analyse } from './engine/handler.js';

// maxPixels (optional): a larger photo is drawn shrunk to that many pixels
export async function decodeToBGR(body, maxPixels = 0) {
  const t = performance.now();
  const bm = await createImageBitmap(new Blob([body]), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
  const s = maxPixels > 0 && bm.width * bm.height > maxPixels ? Math.sqrt(maxPixels / (bm.width * bm.height)) : 1;
  const w = Math.max(1, Math.floor(bm.width * s)), h = Math.max(1, Math.floor(bm.height * s));
  const c = new OffscreenCanvas(w, h), x = c.getContext('2d', { willReadFrequently: true });
  x.drawImage(bm, 0, 0, w, h);
  const d = x.getImageData(0, 0, w, h).data;
  const img = fromRGBA(d, w, h);
  bm.close();
  return { img, decode_s: (performance.now() - t) / 1000 };
}

// state: {cold, init_s, env} kept by the environment between invocations
export async function invoke(state, run, backend, body, query) {
  const cold = state.cold;
  state.cold = false;
  const t0 = performance.now();
  try {
    if (!body || !body.byteLength) return { statusCode: 400, body: { message: 'send one photo as the request body' } };
    let decoded;
    try { decoded = await decodeToBGR(body); } catch (e) {
      const head = Array.from(new Uint8Array(body, 0, Math.min(4, body.byteLength)), (b) => b.toString(16).padStart(2, '0')).join('');
      return { statusCode: 400, body: { message: `cannot decode the photo in this browser (${e.message || e}; ${body.byteLength} bytes starting ${head}); HEIC works in Safari only` } };
    }
    const r = await analyse(decoded.img, decoded.decode_s, query, run, backend);
    r.lambda = { cold, memory_mb: null, maxrss_mb: null, init_s: cold ? Math.round(state.init_s * 1000) / 1000 : null,
      handler_ms: Math.round(performance.now() - t0), environment: state.env };
    return { statusCode: 200, body: r };
  } catch (e) {
    return { statusCode: 400, body: { message: `${e.name || 'Error'}: ${e.message || e}` } };
  }
}
