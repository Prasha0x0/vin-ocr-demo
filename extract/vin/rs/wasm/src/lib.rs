//! vinread-wasm: the same reader as the Lambda (rs/core: decode, detector bands, boxes, strips,
//! CTC, rules, answer JSON) for the browser. Inference is done by the page with onnxruntime-web:
//! the page gives a function `run(model, dims, data)` that returns a Promise of
//! `{dims: number[], data: Float32Array}` (the first output of the named model).
//!
//! JavaScript (build: `wasm-pack build rs/wasm --target web --out-dir ../pkg --out-name vinread`):
//!   import init, { setup, analyse } from './vinread.js';
//!   await init();
//!   setup(run, recChars, fastChars, memoryMb); // recChars: text of rec_v6small.chars, fastChars: rec_v6tiny.chars;
//!                                              // memoryMb: the tier as a Lambda MemorySize (0 = full)
//!   const json = await analyse(bytes, '{}');   // bytes: Uint8Array of the photo; answer as the Lambda's JSON
//! Model names passed to `run`: the tags of the default settings (det_v6tiny, det_v6small,
//! rec_v6small, rec_v6tiny), so the page loads models/<name>.onnx.
use js_sys::{Array, Float32Array, Function, Reflect};
use std::cell::RefCell;
use vinread_core::backend::{Kind, Net, NetFuture, Shape};
use vinread_core::{Cfg, Reader};
use wasm_bindgen::prelude::*;
use wasm_bindgen_futures::JsFuture;

struct JsNet { name: String, run: Function }

impl Net for JsNet {
    fn run(&mut self, shape: Shape, data: Vec<f32>) -> NetFuture<'_> {
        let name = JsValue::from_str(&self.name);
        let dims: Array = shape.iter().map(|&d| JsValue::from_f64(d as f64)).collect();
        let arr = Float32Array::from(data.as_slice());
        let call = self.run.call3(&JsValue::NULL, &name, &dims, &arr);
        Box::pin(async move {
            let p = call.map_err(|e| format!("run: {e:?}"))?;
            let out = JsFuture::from(js_sys::Promise::from(p)).await.map_err(|e| format!("run: {e:?}"))?;
            let dims = Reflect::get(&out, &JsValue::from_str("dims")).map_err(|e| format!("{e:?}"))?;
            let data = Reflect::get(&out, &JsValue::from_str("data")).map_err(|e| format!("{e:?}"))?;
            let dims: Vec<usize> = Array::from(&dims).iter().map(|v| v.as_f64().unwrap_or(0.0) as usize).collect();
            Ok((dims, Float32Array::from(data).to_vec()))
        })
    }
}

thread_local! { static READER: RefCell<Option<Reader>> = const { RefCell::new(None) }; }

fn classes(text: &str) -> Vec<char> {
    text.lines().map(|l| match l { "<blank>" => '\0', "<space>" => ' ', s => s.chars().next().unwrap_or('?') }).collect()
}

thread_local! { static TIER: RefCell<String> = const { RefCell::new(String::new()) }; }

/// Memory for decoding one photo in the browser (MB, Cfg::decode_mb). The browser has no Lambda
/// MemorySize, so the tier's memory_mb does not set it. 400 MB decodes every phone photo up to
/// 48 MP in full (8,064 x 6,048 with an EXIF turn: 292 MB) and larger (or progressive 48 MP)
/// JPEGs at 1/2 or 1/4 size
/// (the reader shrinks every photo to full_max, 2,000 px, anyway). A photo that does not fit, such
/// as a 12,000 x 12,000 PNG (432 MB as RGB), gets `retake` before the decode, so the wasm heap
/// (at most 4 GB, and it never shrinks) does not grow past what a phone browser can give.
const BROWSER_DECODE_MB: usize = 400;

/// Make the reader once: `run` does the inference; the class lists are the .chars files' text.
/// `memory_mb` chooses the tier as a Lambda MemorySize does (PIPELINE.md: below 1,024 lite, below
/// 1,769 mid, else full; 0 or undefined = full). The browser has no time limit, so the lite tier's
/// work guard (work_max) stays off, and the retry always runs at retry_side (its fallback is for
/// the guard only). The decode budget is BROWSER_DECODE_MB for every tier.
#[wasm_bindgen]
pub fn setup(run: Function, rec_chars: String, fast_chars: String, memory_mb: Option<u32>) {
    let mb = memory_mb.unwrap_or(0) as usize;
    let mut c = Cfg::default();
    c.apply_tier(mb);
    c.decode_mb = BROWSER_DECODE_MB;
    let tier = c.tier(if mb > 0 { Some(mb) } else { None });
    TIER.with(|t| *t.borrow_mut() = tier.to_string());
    let net = |name: &str| -> Box<dyn Net> { Box::new(JsNet { name: name.to_string(), run: run.clone() }) };
    let det2 = if !c.det2.is_empty() && c.det2 != c.det { Some(net(&c.det2)) } else { None };
    let fast = if c.rec_fast.is_empty() { None } else { Some((net(&c.rec_fast), classes(&fast_chars))) };
    let r = Reader::from_nets(c.clone(), Kind::Ort, net(&c.det), det2, (net(&c.rec), classes(&rec_chars)), fast);
    READER.with(|cell| *cell.borrow_mut() = Some(r));
}

/// The tier chosen by setup ("lite", "mid", "full").
#[wasm_bindgen]
pub fn tier() -> String { TIER.with(|t| t.borrow().clone()) }

/// The default settings' model names, in the order det, det2, rec, fast ("" when unused).
#[wasm_bindgen]
pub fn models() -> Array {
    let c = Cfg::default();
    [c.det.clone(), if c.det2 != c.det { c.det2.clone() } else { String::new() }, c.rec.clone(), c.rec_fast.clone()]
        .iter().map(|s| JsValue::from_str(s)).collect()
}

/// Read one photo: the answer JSON of the Lambda (bench fields and the output contract).
#[wasm_bindgen]
pub async fn analyse(bytes: Vec<u8>, _params_json: String) -> Result<String, JsValue> {
    let mut r = READER.with(|cell| cell.borrow_mut().take()).ok_or_else(|| JsValue::from_str("call setup() first"))?;
    let a = r.read_async(&bytes).await;
    let backend = format!("{} {} tier (browser, onnxruntime-web)", r.backend_name(), tier());
    READER.with(|cell| *cell.borrow_mut() = Some(r));
    let lambda = serde_json::json!({"cold": false, "memory_mb": null, "maxrss_mb": null, "init_s": null});
    Ok(a.bench_json(&backend, lambda).to_string())
}
