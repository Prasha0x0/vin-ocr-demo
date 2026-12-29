# Build and run it yourself

This page tells how to build the engine, the Lambda image and the browser demo from this
repository, and how to run the benchmark tools and the tests. To only try the reader, use the
[Quick start](../README.md#quick-start). To deploy it, see
[Deploy it on AWS Lambda](../README.md#deploy-it-on-aws-lambda).

All steps run on a Linux x86_64 machine (or WSL 2).

| You need | Tested version | For |
| -------- | -------------- | --- |
| git, curl, tar, a C compiler (`build-essential`) | as in Ubuntu 24.04 | all steps |
| [Rust](https://rustup.rs/) (stable, from rustup) | 1.100 | steps 1 and 5 |
| [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 by itself) | 0.13 | steps 1 and 5 |
| Python 3.10 or later | 3.13 | step 4 |
| Docker | 26.1 | steps 2 and 3 |
| Node.js | 22.21 | step 5 |

```bash
git clone https://github.com/Prasha0x0/vin-ocr-demo.git
cd vin-ocr-demo
```

## 1. Build the engine and read photos

```bash
# Models: download PP-OCRv6 from the RapidOCR mirror (SHA-256 checked), cut the recognisers to 71 classes
uv run --python 3.12 --with numpy --with onnx python extract/vin/make_models.py \
  --out extract/vin/models --tags det_v6tiny det_v6small rec_v6small rec_v6tiny

# ONNX Runtime 1.32 (the release library; the engine loads it at run time)
curl -sSfL https://github.com/microsoft/onnxruntime/releases/download/v1.32.0/onnxruntime-linux-x64-1.32.0.tgz | tar -xz -C /tmp

# The command-line reader (about 1 to 2 minutes on 8 cores)
cargo build --locked --release -p vinread --manifest-path extract/vin/rs/Cargo.toml

# Tell the reader where the library and the models are (run from the repository folder)
export ORT_DYLIB_PATH=/tmp/onnxruntime-linux-x64-1.32.0/lib/libonnxruntime.so VIN_MODELS=extract/vin/models

# Read photos: one JSON line per photo
extract/vin/rs/target/release/vinread --batch photo.jpg
```

The reader writes its start-up line to stderr (for example `init 0.483 s, rss 91.6 MB, backend
ort`) and one JSON line per photo to stdout. [The answer](#the-answer) explains the fields.

Without a MemorySize the reader runs the full tier on all visible cores, with no work guard. To try
a tier, set the MemorySize, for example `AWS_LAMBDA_FUNCTION_MEMORY_SIZE=256`. The tuning settings
are `VIN_<NAME>` environment variables, listed in `extract/vin/rs/core/src/cfg.rs`. You do not need
any of them.

## 2. Build the Lambda image and run it locally

The build takes 25 minutes to 1 hour on 4 cores, because it compiles a minimal ONNX Runtime with
only the models' operators (for 128 and 192 MB). It downloads the models itself.

```bash
# --provenance=false: one plain image manifest, which AWS Lambda accepts
docker build --provenance=false -f extract/vin/lambda/Dockerfile.rs -t vin-ocr-lambda .
```

To skip the build, use `ghcr.io/prasha0x0/vin-ocr-demo/lambda:7cfa5350` in place of
`vin-ocr-lambda` below.

The Lambda base image contains the AWS Runtime Interface Emulator. So the function runs on your
computer, takes the same events as on AWS and prints the same `REPORT` line:

```bash
MEM=1769   # the MemorySize to imitate
# The memory limit and the CPU share (MemorySize / 1,769 vCPUs) of a Lambda of that size
docker run --rm -d --name vin --memory ${MEM}m --memory-swap ${MEM}m --cpus $(awk "BEGIN {print $MEM / 1769}") \
  -e AWS_LAMBDA_FUNCTION_MEMORY_SIZE=$MEM -p 9000:8080 vin-ocr-lambda
sleep 2
printf '{"body_b64": "%s"}' "$(base64 < photo.jpg | tr -d '\n')" > event.json
curl -sS -XPOST localhost:9000/2015-03-31/functions/function/invocations -d @event.json > answer.json
grep -o '"status":"[a-z]*"' answer.json
docker logs vin | grep REPORT
docker rm -f vin
```

The `REPORT` line shows the time on your computer. These times are not comparable with the
published tables (see [SCORES.md](SCORES.md#how-the-numbers-are-made)). The emulator always reports
`Max Memory Used` as the full MemorySize. The reader's own peak is `maxrss_mb` in the answer's
`lambda` field.

`extract/vin/lambda/rie_smoke.sh <image> <MemorySize> <photo folder>` runs every photo of a folder
at one MemorySize, with the CPU share and the memory limit of Lambda and no network.

## 3. Measure in the Lambda stand-in

[BENCHMARK.md](BENCHMARK.md) tells how to start fakecloud with the CPU wrapper and how to measure an
image with `tools/standin_bench.py`. The baseline images come from `lambda/Dockerfile` (one image
per engine, `--build-arg ENGINE=...`) and `prior/pc-reader/lambda/Dockerfile` (the earlier reader).

You need photos for this step. `python3 tools/web_photos.py download mydata/web` gets the 68
Wikimedia Commons photos. Then give `mydata` as the photo folder. The inspection photos are
private. Give `standin_bench.py` the option `--runs-dir /tmp/my-runs`: without it, the new run goes
into `measurements/runs/`, and the scoreboard then no longer gives the published report.

## 4. Run the scoreboard and the tests

The scoreboard needs only Python 3.10 or later (no packages). It takes a few minutes:

```bash
python3 tools/scoreboard.py                                             # table of every run
python3 tools/scoreboard.py --auto --check --report /tmp/SCOREBOARD.md  # judge the reader against every baseline
```

The last line is `NOT MET: 29 of 342 checks failed` (see [SCORES.md](SCORES.md#what-is-not-met-yet)).

The tests of the scoreboard, the run format and the evaluation use made-up data, so they need no
photos:

```bash
uv run --python 3.12 --with pytest pytest tests/                          # ends with "19 passed"
cargo test --locked --release --manifest-path extract/vin/rs/Cargo.toml   # the engine's 6 Rust tests
```

## 5. Build and serve the browser demo

You need the models of step 1, the `wasm32-unknown-unknown` Rust target and the `wasm-bindgen` CLI
of the version in `extract/vin/rs/Cargo.lock` (0.2.130).

```bash
rustup target add wasm32-unknown-unknown
cargo install --locked wasm-bindgen-cli --version 0.2.130
cd extract/vin/rs
cargo build --locked --release -p vinread-wasm --target wasm32-unknown-unknown
wasm-bindgen --target web --out-name vinread --out-dir pkg target/wasm32-unknown-unknown/release/vinread_wasm.wasm
cd ../../..

# Models for the page: the reader's models (step 1) and RapidOCR's models for the other engines
uv run --python 3.12 --with rapidocr==3.10.1 --with onnxruntime==1.32.0 --with onnx \
  python browser/prepare_models.py demo/.build/models extract/vin/models

# Sample photos: the demo's photos are not in this repository; start with none
mkdir -p demo/.build/samples && echo '[]' > demo/.build/samples/samples.json

cd demo && npm ci && npm run build && npm run serve    # then open http://localhost:8080
```

`browser/make_samples.py` makes the sample gallery from a folder of photos with their credits.

With only Docker, one command does all of step 5 and makes the `web` image (about 6 minutes on
8 cores; it has no sample photos):

```bash
docker build -f docker/web.Dockerfile -t vin-ocr-web .
docker run --rm -p 8080:8080 vin-ocr-web
```

## 6. Deploy the demo to Cloudflare Pages

You need a free Cloudflare account. Give your own project name in place of `my-vin-demo`. Run
these commands in `demo/` after step 5:

```bash
npx wrangler login
npx wrangler pages project create my-vin-demo --production-branch main
npx wrangler pages deploy dist --project-name my-vin-demo --branch main
```

The build checks the limits of Cloudflare Pages (25 MiB a file, fewer than 20,000 files) and writes
the `_headers` file for cross-origin isolation (the WebAssembly threads need it).

## Container images

Public images on the GitHub Container Registry (`docker pull` needs no account):

| Image | Tags | What it is |
| ----- | ---- | ---------- |
| `ghcr.io/prasha0x0/vin-ocr-demo/lambda` | `7cfa5350`, `latest` | The reader (engine 7cfa5350) as an AWS Lambda container image (x86_64). This is the measured image (digest `sha256:70f1e010...`). Download about 220 MB. |
| | `1.1.0` | The same engine, built by GitHub Actions (`.github/workflows/images.yml`) with a signed build record. It gives the same answers as the measured image on the 68 public photos. Download about 108 MB. |
| | `1c5ef901`, `1.0.0` | The earlier engine version. |
| `ghcr.io/prasha0x0/vin-ocr-demo/web` | `7cfa5350`, `latest` | The browser demo (engine 7cfa5350) on port 8080, with the sample photos of the online demo. Download about 252 MB. |
| | `1.1.0` | The same demo, built by GitHub Actions, with no sample photos. |
| | `2026-12-14`, `1.0.0` | The demo with the earlier engine version. |

`latest` moves to each new measured engine. Use a fixed tag when you must get the same image later.
The images are for x86_64. On a Mac with Apple silicon, add `--platform linux/amd64` after
`docker run`; Docker then emulates the processor, which makes the Lambda image slow.

## The answer

`--batch` and the Lambda give the same main fields:

| Field | Meaning |
| ----- | ------- |
| `text` (also `vin`) | The identifier, or an empty string |
| `kind` | `vin`, `hin`, `serial` or `other` |
| `status` | `ok` (the reader has proof), `review` (a person must look) or `retake` (no identifier found) |
| `reason` | Why the reader chose this status, in words |
| `confidence` | 0 to 1, from the recogniser's character scores |
| `checksum_ok` | `true` or `false` for a 17-character VIN (check digit), else `null` |
| `candidates` | Other identifier-like texts on the photo |
| `orientation` | The turn (0, 90, 180 or 270 degrees, clockwise) that made the text read left to right |
| `method` | How the identifier was found, for example `label, below` |
| `box` | The 4 corners of the identifier, as `[x, y]` pixels of the photo |
| `items` | Every text line read: `text`, `score` (0 to 1) and `box` |

A photo that the reader cannot decode gives the status `retake`, with the decoder's error as the
`reason`. `--batch` adds `file`, the times (`ms`, `cpu_ms` and the time of each stage) and the memory
(`rss_mb`). The Lambda adds `lambda` (`cold`, `init_s`, `maxrss_mb`, `memory_mb`), `timing`,
`orig_size`, `backend` and the fields of an earlier bench API (`reasons`, `vins`, `mean_conf`,
`rotation`, `quality`, `skipped_ocr`). `quality` and `skipped_ocr` are fixed placeholders: this
reader has no quality gate. The keys come in alphabetical order.

## Problems

| Problem | Fix |
| ------- | --- |
| `port is already allocated` | Another program uses the port. Use another one, for example `-p 8081:8080`. |
| `curl` prints nothing, or `Connection refused` | The function had not started. Wait 2 seconds and send the event again. |
| `{"message": "send one photo as the request body"}` | The event had no photo. Check that `event.json` is not empty. |
| The reader is very slow on a Mac | The images are for x86_64. Apple silicon emulates them. |
| `curl: (22) ... 429` when you get a Commons photo | Wikimedia Commons limits downloads. Wait a minute and try again. |

## Request size

For a buffered synchronous invocation, AWS limits each request and each response to 6 MB (1 MB = 1,024 KB). Base64 uses four characters per three input bytes before JSON overhead. A JPEG of about 4 MB or less leaves room for the event fields. [AWS Lambda quotas, function configuration and execution](https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html).
