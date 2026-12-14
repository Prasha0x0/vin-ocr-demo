//! vinread-core: reads the identifier (VIN, HIN, serial) from one plate photo.
//!
//! The steps are described in extract/vin/PIPELINE.md. This crate is the engine: the Lambda
//! handler and the dev batch command are in the `vinread` crate (cli/). Inference runs behind the
//! [`backend::Net`] trait, with an ONNX Runtime backend (feature `ort`) and a pure-Rust tract
//! backend (feature `tract`, also for wasm32).
pub mod backend;
pub mod cfg;
pub mod det;
pub mod img;
pub mod reader;
pub mod rules;

pub use cfg::Cfg;
pub use reader::{Answer, Reader, Stats};
