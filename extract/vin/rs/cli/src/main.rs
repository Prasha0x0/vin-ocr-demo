//! vinread: the candidate reader as an AWS Lambda custom runtime (`bootstrap` on provided.al2023)
//! and as commands for dev runs.
//!
//!   vinread --batch photo [photo ...]   one JSON line per photo: file, the contract fields, timing, stats
//!   vinread --event event.json          answer one Lambda event as the handler would
//!   vinread                             with AWS_LAMBDA_RUNTIME_API set: the runtime loop
//!
//! Events (as lambda/handler.py): API Gateway v1/v2 proxy events (base64 body) or a direct invoke
//! {"body_b64": ...} (also {"image_b64": ...}). Settings: VIN_* environment variables (core/src/cfg.rs);
//! VIN_BACKEND=ort|tract; models from VIN_MODELS (default: <binary folder>/models).
use serde_json::{json, Value};
use std::io::{Read, Write};
use std::net::TcpStream;
use std::path::PathBuf;
use std::time::Instant;
use vinread_core::{backend::Kind, Cfg, Reader};

/// After each photo: give freed heap pages back to the system (glibc malloc_trim), so the
/// fragments of one photo do not add up to a higher peak over a warm container's many photos.
/// VIN_TRIM=0 turns it off.
fn trim() {
    #[cfg(all(target_os = "linux", target_env = "gnu"))]
    if std::env::var("VIN_TRIM").map(|v| v != "0").unwrap_or(true) {
        unsafe { libc::malloc_trim(0) };
    }
}

fn rss_mb() -> f64 {
    let mut u: libc::rusage = unsafe { std::mem::zeroed() };
    unsafe { libc::getrusage(libc::RUSAGE_SELF, &mut u) };
    u.ru_maxrss as f64 / 1024.0
}

fn cpu_s() -> f64 {
    let mut t: libc::timespec = unsafe { std::mem::zeroed() };
    unsafe { libc::clock_gettime(libc::CLOCK_PROCESS_CPUTIME_ID, &mut t) };
    t.tv_sec as f64 + t.tv_nsec as f64 * 1e-9
}

fn b64decode(s: &str) -> Vec<u8> {
    let mut t = [255u8; 256];
    for (i, c) in b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/".iter().enumerate() { t[*c as usize] = i as u8; }
    t[b'-' as usize] = 62;
    t[b'_' as usize] = 63;
    let mut out = Vec::with_capacity(s.len() * 3 / 4);
    let (mut val, mut bits) = (0u32, -8i32);
    for &c in s.as_bytes() {
        let v = t[c as usize];
        if v == 255 { continue; }
        val = (val << 6) | v as u32;
        bits += 6;
        if bits >= 0 { out.push(((val >> bits) & 0xFF) as u8); bits -= 8; }
    }
    out
}

fn handle(r: &mut Reader, event: &str, cold: bool, init_s: f64, memory_mb: Option<u64>) -> String {
    let ev: Value = serde_json::from_str(event).unwrap_or(Value::Null);
    let apigw = ev.get("requestContext").is_some() || ev.get("httpMethod").is_some() || ev.get("routeKey").is_some();
    let raw = if let Some(b) = ev.get("body_b64").and_then(|v| v.as_str()) {
        b64decode(b)
    } else if let Some(b) = ev.get("body").and_then(|v| v.as_str()) {
        if ev.get("isBase64Encoded").and_then(|v| v.as_bool()).unwrap_or(false) { b64decode(b) } else { b.as_bytes().to_vec() }
    } else if let Some(b) = ev.get("image_b64").and_then(|v| v.as_str()) {
        b64decode(b)
    } else { vec![] };
    let (code, body) = if raw.is_empty() {
        (400, json!({"message": "send one photo as the request body"}))
    } else {
        // check of the runtime loop's panic path (lambda/rie_smoke.sh with -e VIN_TEST_PANIC=1)
        if std::env::var("VIN_TEST_PANIC").is_ok_and(|v| v == "1") { panic!("VIN_TEST_PANIC is set"); }
        let a = r.read(&raw);
        trim();
        let lambda = json!({"cold": cold, "memory_mb": memory_mb, "maxrss_mb": rss_mb().round() as i64,
                            "init_s": if cold { json!((init_s * 1000.0).round() / 1000.0) } else { Value::Null }});
        (200, a.bench_json(&r.backend_name(), lambda))
    };
    if apigw {
        json!({"statusCode": code, "headers": {"content-type": "application/json"}, "body": body.to_string()}).to_string()
    } else { body.to_string() }
}

/// An invocation error to the runtime API, with the error type header Lambda expects.
fn http_err(host: &str, path: &str, body: &str) -> std::io::Result<(Vec<(String, String)>, Vec<u8>)> {
    http_h(host, "POST", path, body, "Lambda-Runtime-Function-Error-Type: Runtime.HandlerPanic\r\n")
}

/// One HTTP/1.1 request to the Lambda runtime API (Connection: close): (headers, body).
fn http(host: &str, method: &str, path: &str, body: &str) -> std::io::Result<(Vec<(String, String)>, Vec<u8>)> {
    http_h(host, method, path, body, "")
}

fn http_h(host: &str, method: &str, path: &str, body: &str, extra: &str) -> std::io::Result<(Vec<(String, String)>, Vec<u8>)> {
    let mut s = TcpStream::connect(host)?;
    write!(s, "{method} {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\nContent-Type: application/json\r\n{extra}Content-Length: {}\r\n\r\n", body.len())?;
    s.write_all(body.as_bytes())?;
    let mut all = Vec::new();
    s.read_to_end(&mut all)?;
    let he = all.windows(4).position(|w| w == b"\r\n\r\n").ok_or_else(|| std::io::Error::other("no header end"))?;
    let head = String::from_utf8_lossy(&all[..he]).to_string();
    let mut headers = Vec::new();
    for line in head.lines().skip(1) {
        if let Some((k, v)) = line.split_once(':') { headers.push((k.trim().to_ascii_lowercase(), v.trim().to_string())); }
    }
    let mut body = all[he + 4..].to_vec();
    if headers.iter().any(|(k, v)| k == "transfer-encoding" && v.contains("chunked")) {
        let mut out = Vec::new();
        let mut p = 0;
        while p < body.len() {
            let Some(e) = body[p..].windows(2).position(|w| w == b"\r\n") else { break };
            let n = usize::from_str_radix(String::from_utf8_lossy(&body[p..p + e]).trim(), 16).unwrap_or(0);
            if n == 0 { break; }
            out.extend_from_slice(&body[p + e + 2..p + e + 2 + n]);
            p += e + 2 + n + 2;
        }
        body = out;
    }
    Ok((headers, body))
}

fn main() {
    let t0 = Instant::now();
    let args: Vec<String> = std::env::args().collect();
    let exe_dir = std::env::current_exe().ok().and_then(|p| p.parent().map(|d| d.to_path_buf())).unwrap_or_else(|| PathBuf::from("."));
    let models = std::env::var("VIN_MODELS").map(PathBuf::from).unwrap_or_else(|_| exe_dir.join("models"));
    // Small MemorySize: the minimal ONNX Runtime (only the models' operators, ORT-format models)
    // needs about 25 MB less after init and 45 MB less at the peak, but about 30% more CPU
    // (measured on the dev host: 826 against 626 ms mean on the dev photos), so it is used only below
    // VIN_MIN_ORT_BELOW_MB (default 256: 128 and 192 MB, where the release library does not fit).
    if let (Ok(m), Ok(min_lib)) = (std::env::var("AWS_LAMBDA_FUNCTION_MEMORY_SIZE"), std::env::var("VIN_ORT_MIN_DYLIB")) {
        let below: u64 = std::env::var("VIN_MIN_ORT_BELOW_MB").ok().and_then(|v| v.parse().ok()).unwrap_or(256);
        if m.trim().parse::<u64>().is_ok_and(|mb| mb < below) {
            std::env::set_var("ORT_DYLIB_PATH", min_lib);
            std::env::set_var("VIN_MODEL_EXT", "ort");
        }
    }
    let cfg = Cfg::from_env();
    let kind = Kind::from_env();
    let make = || Reader::new(cfg.clone(), &models, kind);

    if args.len() >= 2 && args[1] == "--batch" {
        let mut r = make().unwrap_or_else(|e| { eprintln!("init failed: {e}"); std::process::exit(1) });
        eprintln!("init {:.3} s, rss {:.1} MB, backend {}", t0.elapsed().as_secs_f64(), rss_mb(), kind.name());
        for f in &args[2..] {
            let raw = std::fs::read(f).unwrap_or_default();
            let c0 = cpu_s();
            let a = r.read(&raw);
            trim();
            let cpu_ms = (cpu_s() - c0) * 1000.0;
            let mut m = a.contract_json();
            let name = f.rsplit('/').next().unwrap_or(f);
            m.insert("file".into(), json!(name));
            let st = &r.st;
            for (k, v) in [("cpu_ms", cpu_ms), ("ms", (a.decode_s + a.ocr_s) * 1000.0), ("det_ms", st.det_ms), ("rec_ms", st.rec_ms), ("rec_fast_ms", st.rec_fast_ms),
                           ("decode_ms", st.decode_ms), ("rss_mb", rss_mb())] {
                m.insert(k.into(), json!((v * 10.0).round() / 10.0));
            }
            m.insert("det_runs".into(), json!(st.det_runs));
            m.insert("strips".into(), json!(st.strips));
            m.insert("rec_cols".into(), json!(st.rec_cols));
            m.insert("fast_cols".into(), json!(st.fast_cols));
            m.insert("det_px".into(), json!(st.det_px));
            m.insert("det2_px".into(), json!(st.det2_px));
            println!("{}", Value::Object(m));
        }
        eprintln!("maxrss {:.1} MB", rss_mb());
        return;
    }
    if args.len() >= 3 && args[1] == "--event" {
        let mut r = make().unwrap_or_else(|e| { eprintln!("init failed: {e}"); std::process::exit(1) });
        let ev = std::fs::read_to_string(&args[2]).unwrap_or_default();
        println!("{}", handle(&mut r, &ev, true, t0.elapsed().as_secs_f64(), None));
        return;
    }
    let Ok(api) = std::env::var("AWS_LAMBDA_RUNTIME_API") else {
        eprintln!("usage: vinread --batch photo... | --event event.json   (or run as a Lambda with AWS_LAMBDA_RUNTIME_API)");
        std::process::exit(2);
    };
    let mut r = match make() {
        Ok(r) => r,
        Err(e) => {
            let _ = http(&api, "POST", "/2018-06-01/runtime/init/error", &json!({"errorMessage": e, "errorType": "InitError"}).to_string());
            std::process::exit(1);
        }
    };
    let init_s = t0.elapsed().as_secs_f64();
    let memory_mb = std::env::var("AWS_LAMBDA_FUNCTION_MEMORY_SIZE").ok().and_then(|v| v.parse().ok());
    let mut cold = true;
    loop {
        let Ok((hd, ev)) = http(&api, "GET", "/2018-06-01/runtime/invocation/next", "") else {
            std::thread::sleep(std::time::Duration::from_millis(10));
            continue;
        };
        let get = |name: &str| hd.iter().find(|(k, _)| k == name).map(|(_, v)| v.clone());
        let id = get("lambda-runtime-aws-request-id").unwrap_or_default();
        // X-Ray: the trace id of this invocation, as the AWS runtimes set it
        match get("lambda-runtime-trace-id") {
            Some(t) => std::env::set_var("_X_AMZN_TRACE_ID", t),
            None => std::env::remove_var("_X_AMZN_TRACE_ID"),
        }
        // the work guard also plans within the invocation's time left
        let now_ms = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs_f64() * 1000.0).unwrap_or(0.0);
        let left = get("lambda-runtime-deadline-ms").and_then(|v| v.trim().parse::<f64>().ok()).map(|d| d - now_ms);
        r.set_deadline_ms(left);
        let event = String::from_utf8_lossy(&ev).to_string();
        // a panic is caught and reported as this invocation's error, so the environment lives on
        // (no cold start); the reader is made again, as a panic may leave it half-way through a photo
        let res = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| handle(&mut r, &event, cold, init_s, memory_mb)));
        match res {
            Ok(out) => { let _ = http(&api, "POST", &format!("/2018-06-01/runtime/invocation/{id}/response"), &out); }
            Err(p) => {
                let msg = p.downcast_ref::<String>().cloned().or_else(|| p.downcast_ref::<&str>().map(|s| s.to_string()))
                    .unwrap_or_else(|| "panic".into());
                let body = json!({"errorMessage": format!("the reader failed on this photo: {msg}"), "errorType": "Runtime.HandlerPanic"}).to_string();
                let _ = http_err(&api, &format!("/2018-06-01/runtime/invocation/{id}/error"), &body);
                drop(r);
                r = match make() {
                    Ok(r) => r,
                    Err(e) => { eprintln!("reader could not be made again: {e}"); std::process::exit(1) }
                };
            }
        }
        cold = false;
    }
}
