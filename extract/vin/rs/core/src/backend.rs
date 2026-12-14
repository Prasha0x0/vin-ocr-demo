//! Inference behind one trait, with two backends:
//! - `ort`: ONNX Runtime through the `ort` crate (library loaded at run time: ORT_DYLIB_PATH, or
//!   libonnxruntime.so next to the binary), memory arena and memory pattern off, fixed threads;
//! - `tract`: pure Rust (no native library; also builds for wasm32).
use std::path::Path;

pub type Shape = [usize; 4];
pub type NetOut = Result<(Vec<usize>, Vec<f32>), String>;
/// A run's result. Native backends return it at once; the browser's (onnxruntime-web, called from
/// JavaScript) later, which is why the reader's steps are async.
pub type NetFuture<'a> = std::pin::Pin<Box<dyn std::future::Future<Output = NetOut> + 'a>>;
/// The results of several independent runs, in the order of the jobs.
pub type ManyOut = Result<Vec<(Vec<usize>, Vec<f32>)>, String>;
pub type ManyFuture<'a> = std::pin::Pin<Box<dyn std::future::Future<Output = ManyOut> + 'a>>;

/// One loaded network: one input (N x 3 x H x W, f32), first output returned with its shape.
pub trait Net {
    fn run(&mut self, shape: Shape, data: Vec<f32>) -> NetFuture<'_>;
    /// Several independent runs (detector bands, recogniser batches). A backend with several
    /// workers (ONNX Runtime with `workers` > 1) runs them at once on its own threads; the results
    /// do not depend on the number of workers. The default runs them one after the other.
    fn run_many(&mut self, jobs: Vec<(Shape, Vec<f32>)>) -> ManyFuture<'_> {
        Box::pin(async move {
            let mut out = Vec::with_capacity(jobs.len());
            for (s, d) in jobs { out.push(self.run(s, d).await?); }
            Ok(out)
        })
    }
    /// How many runs this network does at once (1 = one after the other).
    fn workers(&self) -> usize { 1 }
}

/// Run a future that is ready at once (native backends) to its end.
pub fn block_on<F: std::future::Future>(f: F) -> F::Output {
    let mut f = std::pin::pin!(f);
    let mut cx = std::task::Context::from_waker(std::task::Waker::noop());
    loop {
        if let std::task::Poll::Ready(v) = f.as_mut().poll(&mut cx) { return v; }
    }
}

/// Which backend loads the models.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Kind { Ort, Tract }

impl Kind {
    pub fn from_env() -> Kind {
        match std::env::var("VIN_BACKEND").ok().as_deref() {
            Some("tract") => Kind::Tract,
            Some("ort") => Kind::Ort,
            _ => if cfg!(feature = "ort") { Kind::Ort } else { Kind::Tract },
        }
    }
    pub fn name(&self) -> &'static str { match self { Kind::Ort => "ort", Kind::Tract => "tract" } }
}

/// Load a network: `threads` ONNX Runtime intra-op threads per session, `workers` sessions that
/// run independent jobs at once (run_many). tract ignores both.
pub fn load(kind: Kind, path: &Path, threads: usize, workers: usize) -> Result<Box<dyn Net>, String> {
    let _ = (path, threads, workers);
    match kind {
        #[cfg(feature = "ort")]
        Kind::Ort => ort_backend::load(path, threads, workers),
        #[cfg(feature = "tract")]
        Kind::Tract => tract_backend::load(path, threads, workers),
        #[allow(unreachable_patterns)]
        _ => Err(format!("backend {} is not built in", kind.name())),
    }
}

/// The class list written by make_models.py beside a recogniser (<tag>.chars): line 1 is the CTC
/// blank, `<space>` is a space.
pub fn load_classes(model: &Path) -> Result<Vec<char>, String> {
    let p = model.with_extension("chars");
    // the identifier-line recognisers trained here (models/vinrec-*): blank + 0-9 A-Z -
    let stem = model.file_stem().and_then(|s| s.to_str()).unwrap_or("");
    if stem.starts_with("vinrec") && !p.exists() {
        return Ok(std::iter::once('\0').chain("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ-".chars()).collect());
    }
    let t = std::fs::read_to_string(&p).map_err(|e| format!("{}: {e}", p.display()))?;
    Ok(t.lines().map(|l| match l { "<blank>" => '\0', "<space>" => ' ', s => s.chars().next().unwrap_or('?') }).collect())
}

#[cfg(feature = "ort")]
mod ort_backend {
    use super::*;
    use ort::environment::Environment;
    use ort::session::{builder::{GraphOptimizationLevel, PrepackedWeights}, Session};
    use ort::value::Tensor;
    use std::sync::OnceLock;

    /// `s[0]` does the single runs; with several sessions, run_many gives each its own thread.
    /// (The `ort` crate's Session::run needs `&mut`: one ONNX Runtime session per worker.)
    pub struct OrtNet { s: Vec<Session> }

    /// One ONNX Runtime environment per process, telemetry off. The library comes from
    /// ORT_DYLIB_PATH, else libonnxruntime.so beside the binary, else the system's library path.
    fn env() -> Result<&'static Environment, String> {
        static ENV: OnceLock<Result<Environment, String>> = OnceLock::new();
        ENV.get_or_init(|| {
            let beside = std::env::current_exe().ok().and_then(|p| p.parent().map(|d| d.join("libonnxruntime.so")));
            let builder = match (std::env::var_os("ORT_DYLIB_PATH"), beside) {
                (None, Some(p)) if p.exists() => ort::init_from(&p).map_err(|e| e.to_string())?,
                _ => ort::init(),
            };
            builder.with_telemetry(false).build().map_err(|e| e.to_string())
        }).as_ref().map_err(|e| e.clone())
    }

    pub fn load(path: &Path, threads: usize, workers: usize) -> Result<Box<dyn Net>, String> {
        // the workers' sessions share one copy of the prepacked weights (VIN_SHARE_PREPACK=0: each its own)
        let pw = (workers > 1 && std::env::var("VIN_SHARE_PREPACK").map(|v| v != "0").unwrap_or(true)).then(PrepackedWeights::new);
        let s = (0..workers.max(1)).map(|_| session(path, threads, pw.as_ref())).collect::<Result<Vec<_>, _>>()?;
        Ok(Box::new(OrtNet { s }))
    }

    fn session(path: &Path, threads: usize, pw: Option<&PrepackedWeights>) -> Result<Session, String> {
        let mut s = Session::builder(env()?).map_err(|x| x.to_string())?;
        if let Some(pw) = pw { s = s.with_prepacked_weights(pw).map_err(|x| x.to_string())?; }
        let s = s
            .with_optimization_level(GraphOptimizationLevel::Level3).map_err(|x| x.to_string())?
            .with_intra_threads(threads).map_err(|x| x.to_string())?
            .with_inter_threads(1).map_err(|x| x.to_string())?
            .with_memory_pattern(false).map_err(|x| x.to_string())?
            .with_execution_providers([ort::ep::CPU::default().with_arena_allocator(false).build()]).map_err(|x| x.to_string())?;
        // more session entries, "key=value;key=value" (for example session.disable_prepacking=1)
        let mut s = s;
        for kv in std::env::var("VIN_ORT_CONFIG").unwrap_or_default().split(';').filter(|x| !x.is_empty()) {
            if let Some((k, v)) = kv.split_once('=') { s = s.with_config_entry(k.trim(), v.trim()).map_err(|x| x.to_string())?; }
        }
        s.commit_from_file(path).map_err(|x| x.to_string())
    }

    fn run_on(s: &mut Session, shape: Shape, data: Vec<f32>) -> NetOut {
        let t = Tensor::from_array((shape.map(|v| v as i64).to_vec(), data.into_boxed_slice())).map_err(|x| x.to_string())?;
        let out = s.run(ort::inputs![t]).map_err(|x| x.to_string())?;
        let (sh, d) = out[0].try_extract_tensor::<f32>().map_err(|x| x.to_string())?;
        Ok((sh.iter().map(|&v| v as usize).collect(), d.to_vec()))
    }

    /// The jobs over the sessions, each session on its own thread (the caller's thread takes the
    /// first); a shared counter hands out the next job, so a long job does not hold up the rest.
    /// Each job's result depends only on its input, so the answers do not depend on the timing.
    fn run_parallel(ss: &mut [Session], jobs: Vec<(Shape, Vec<f32>)>) -> ManyOut {
        use std::sync::atomic::{AtomicUsize, Ordering};
        use std::sync::Mutex;
        let n = jobs.len();
        let jobs: Vec<Mutex<Option<(Shape, Vec<f32>)>>> = jobs.into_iter().map(|j| Mutex::new(Some(j))).collect();
        let outs: Vec<Mutex<Option<NetOut>>> = (0..n).map(|_| Mutex::new(None)).collect();
        let next = AtomicUsize::new(0);
        let work = |s: &mut Session| loop {
            let i = next.fetch_add(1, Ordering::Relaxed);
            if i >= n { break; }
            let (shape, data) = jobs[i].lock().unwrap().take().unwrap();
            *outs[i].lock().unwrap() = Some(run_on(s, shape, data));
        };
        let work = &work;
        let used = ss.len().min(n);
        let (first, rest) = ss[..used].split_first_mut().unwrap();
        std::thread::scope(|sc| {
            for s in rest.iter_mut() { sc.spawn(move || work(s)); }
            work(first);
        });
        outs.into_iter().map(|o| o.into_inner().unwrap().unwrap()).collect()
    }

    impl Net for OrtNet {
        fn run(&mut self, shape: Shape, data: Vec<f32>) -> NetFuture<'_> {
            let r = run_on(&mut self.s[0], shape, data);
            Box::pin(std::future::ready(r))
        }
        fn run_many(&mut self, jobs: Vec<(Shape, Vec<f32>)>) -> ManyFuture<'_> {
            let r = if self.s.len() > 1 && jobs.len() > 1 {
                run_parallel(&mut self.s, jobs)
            } else {
                jobs.into_iter().map(|(sh, d)| run_on(&mut self.s[0], sh, d)).collect()
            };
            Box::pin(std::future::ready(r))
        }
        fn workers(&self) -> usize { self.s.len() }
    }
}

#[cfg(feature = "tract")]
mod tract_backend {
    use super::*;
    use tract_onnx::prelude::*;

    /// tract cannot simplify the detector's symbolic shapes (strides of 32 and upsampling), so
    /// each input shape gets its own optimised plan, made on first use and kept.
    pub struct TractNet { model: InferenceModel, plans: std::collections::HashMap<Shape, std::sync::Arc<TypedSimplePlan>> }

    pub fn load(path: &Path, _threads: usize, _workers: usize) -> Result<Box<dyn Net>, String> {
        let e = |x: TractError| format!("{x:?}");
        let model = tract_onnx::onnx().with_ignore_value_info(true).with_ignore_output_shapes(true)
            .model_for_path(path).map_err(e)?;
        Ok(Box::new(TractNet { model, plans: Default::default() }))
    }

    impl Net for TractNet {
        fn run(&mut self, shape: Shape, data: Vec<f32>) -> NetFuture<'_> {
            let r = self.run_now(shape, data);
            Box::pin(std::future::ready(r))
        }
    }

    impl TractNet {
        fn run_now(&mut self, shape: Shape, data: Vec<f32>) -> NetOut {
            let e = |x: TractError| format!("{x:?}");
            if !self.plans.contains_key(&shape) {
                let mut m = self.model.clone();
                m.set_input_fact(0, f32::fact(shape).into()).map_err(e)?;
                let plan = m.into_optimized().map_err(e)?.into_runnable().map_err(e)?;
                self.plans.insert(shape, plan);
            }
            let plan = &self.plans[&shape];
            let t = Tensor::from_shape(&shape, &data).map_err(e)?;
            let out = plan.run(tvec!(t.into())).map_err(e)?;
            let a = out[0].to_plain_array_view::<f32>().map_err(e)?;
            Ok((a.shape().to_vec(), a.iter().copied().collect()))
        }
    }
}
