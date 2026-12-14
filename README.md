<h1 align="center">VIN / HIN / Serial Plate Reader</h1>

<p align="center">
  A fast, small OCR reader for vehicle, boat and equipment identifier plates.<br>
  One Rust engine runs as an AWS Lambda container from 128 MB up, and in the browser as WebAssembly.
</p>

<p align="center">
  <a href="https://vin-ocr-demo.pages.dev/"><img src="https://img.shields.io/badge/demo-open%20in%20browser-2ea44f" alt="Open the browser demo"></a>
  <img src="https://img.shields.io/badge/engine-Rust-b7410e" alt="Rust">
  <img src="https://img.shields.io/badge/AWS%20Lambda-from%20128%20MB-ff9900" alt="AWS Lambda from 128 MB">
  <img src="https://img.shields.io/badge/models-PP--OCRv6-blue" alt="PP-OCRv6">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-lightgrey" alt="MIT License"></a>
</p>

<p align="center">
  <a href="https://vin-ocr-demo.pages.dev/"><img src="assets/demo.jpg" width="760" alt="The browser demo reads the VIN on a bus chassis plate. Every text line found has a box on the photo. The answer card shows the VIN, the status ok, the kind vin and the reason: 17 characters after a VIN label, check digit valid."></a>
  <br>
  <sub>The browser demo reads a chassis plate: the VIN, the status <code>ok</code> and the reason. Photo: <a href="https://commons.wikimedia.org/wiki/File:Volvo_BZL_Demonstrator_BV72_KPF_Body_and_Chassis_VIN.jpg">Volvo BZL Demonstrator BV72 KPF Body and Chassis VIN</a> by Hullian111, CC BY-SA 4.0.</sub>
</p>

## Quick start

Pick one. Each takes about a minute. The images are for x86_64 processors. On a Mac with Apple
silicon, add `--platform linux/amd64` after `docker run`: Docker then emulates the processor. The
demo page does not get slower (the reader runs in your browser), but option 3 does. If a command
fails, see [Problems](#problems).

**1. In your browser, with nothing to install.** Open **https://vin-ocr-demo.pages.dev/** and click
a sample photo. This is the browser version (see [Try it in your browser](#try-it-in-your-browser)).

**2. The same page on your own computer.** You need [Docker](https://docs.docker.com/get-started/get-docker/)
(Windows, macOS or Linux). The download is about 250 MB.

```bash
docker run --rm -p 8080:8080 ghcr.io/prasha0x0/vin-ocr-demo/web
```

Open http://localhost:8080, then click a sample photo or drop your own photo on the page. Press
Ctrl+C in the terminal to stop the server.

**3. Read a photo on the command line, with the Lambda image.** You need Docker. The download is
about 220 MB. The first command gets a public photo of a bus chassis plate (by Hullian111, on
Wikimedia Commons, CC BY-SA 4.0).

Linux, macOS or WSL (in Git Bash on Windows, put `MSYS_NO_PATHCONV=1` before `docker run`):

```bash
curl -sSfL -A "vin-ocr-demo-quickstart" -o photo.jpg "https://commons.wikimedia.org/wiki/Special:Redirect/file/Volvo_BZL_Demonstrator_BV72_KPF_Body_and_Chassis_VIN.jpg?width=1920"
docker run --rm -v "$PWD:/w" --entrypoint /var/runtime/bootstrap ghcr.io/prasha0x0/vin-ocr-demo/lambda --batch /w/photo.jpg \
  2>/dev/null | grep -oE '"(kind|reason|status)":"[^"]*"|"text":"[^"]*","vin"' | sed 's/,"vin"$//'
```

Windows PowerShell:

```powershell
curl.exe -sSfL -A "vin-ocr-demo-quickstart" -o photo.jpg "https://commons.wikimedia.org/wiki/Special:Redirect/file/Volvo_BZL_Demonstrator_BV72_KPF_Body_and_Chassis_VIN.jpg?width=1920"
docker run --rm -v "${PWD}:/w" --entrypoint /var/runtime/bootstrap ghcr.io/prasha0x0/vin-ocr-demo/lambda --batch /w/photo.jpg 2>$null | ConvertFrom-Json | Format-List text, kind, status, reason
```

The answer (bash shows the same four values as `"name":"value"` lines):

```text
text   : YV3U1W124NA207687
kind   : vin
status : ok
reason : 17 characters after a VIN label, check digit valid
```

(This photo is in the dev split, which was used to tune the reader. The test results are in
[Results](#results).) The reader writes one JSON line for each photo, with many more fields; remove the part after
`--batch /w/photo.jpg` to see the full line. [The answer](#the-answer) explains every field. To
read your own photos, put them in the same folder and give their names:
`--batch /w/plate1.jpg /w/plate2.jpg`.

## What it is

Cars, trailers, boats and machines carry an identifier plate: a VIN (vehicle identification
number, 17 characters) on a car or a trailer, a HIN (hull identification number) on a boat, or a
serial number on an engine or a machine. People take photos of these plates, for example in an
inspection. General OCR (optical character recognition) engines read all the text on a plate, but
they do not know which text is the identifier. They are also large and slow on a small
[AWS Lambda](https://aws.amazon.com/lambda/) (a cloud function that runs on demand; its
"MemorySize" setting from 128 to 10,240 MB also sets its CPU share and its price).

This project reads the identifier and only the identifier. It finds the text lines, reads them,
and applies the format rules of VINs, HINs and serial plates (check digit, maker codes, label
words such as "VIN" or "Serial No."). It answers with the identifier, its kind and a status:

| Status | Meaning |
| ------ | ------- |
| `ok` | The reader has proof, for example a valid VIN check digit. You can use the answer. |
| `review` | The reader found a likely identifier, but it has no proof. A person must look. |
| `retake` | The reader found no identifier. Take the photo again. |

- **Engine:** Rust, [ONNX Runtime](https://onnxruntime.ai/), and
  [PP-OCRv6](https://github.com/PaddlePaddle/PaddleOCR) text detectors and recognisers, cut to
  the 70 characters that a plate can show (digits, upper- and lower-case letters, space and `- / . : # ( )`). No
  OpenCV, no Python at run time.
- **AWS Lambda:** one container image for every MemorySize from 128 MB. The reader reads
  `AWS_LAMBDA_FUNCTION_MEMORY_SIZE` and does more work when it gets more CPU.
- **Browser:** the same Rust code, compiled to WebAssembly.
- **Benchmark:** a local Lambda stand-in with Lambda's CPU share, 8 baselines and a scoreboard.
  Every run that the scoreboard uses is in this repository, so you can check its numbers.

## Try it in your browser

1. Open **https://vin-ocr-demo.pages.dev/**.
2. Click a sample photo on the left, or drop your own photo on the page.
3. Read the answer card: the identifier, its kind, the status and the reason. The photo shows a
   box around every text line that the reader found.

> [!NOTE]
> **The demo is the browser version, not the Lambda.** It runs the same Rust engine, compiled to
> WebAssembly, on your own computer. Your photo does not leave your computer. A service worker in
> the page acts as the Lambda (`POST /ocr`), so the page shows an answer in the Lambda's JSON form.
> The image steps and the rules are the same Rust code as in the Lambda, but the neural networks
> run on onnxruntime-web 1.31 in place of ONNX Runtime 1.32, so an answer can differ a little.
> The times on the page are the times of your computer and browser. They are not Lambda times.
> The sample photos are public, openly licensed photos (Wikimedia Commons and Roboflow Universe),
> each with its credit under the photo. The inspection photos of the benchmark are not in the demo.

You can also select other engines in the page (RapidOCR models, Tesseract.js) to compare them.
To run the same page on your own computer, use the `web` image (see [Quick start](#quick-start)).

## Container images

The [Quick start](#quick-start) uses two images from the GitHub Container Registry. They are
public: `docker pull` needs no account.

| Image | What it is | Tags |
| ----- | ---------- | ---- |
| `ghcr.io/prasha0x0/vin-ocr-demo/lambda` | The reader as an AWS Lambda container image (x86_64) | `latest` and `7cfa5350`: the exact image of every measurement in this README (`7cfa5350` is the hash of the engine's sources). `sha-<commit>` and `<version>` (from `1.1.0`): built from this repository by GitHub Actions. `1c5ef901` and `1.0.0`: the earlier engine version. |
| `ghcr.io/prasha0x0/vin-ocr-demo/web` | The browser demo, served on port 8080 | `latest` and `7cfa5350`: the files of https://vin-ocr-demo.pages.dev/ (engine 7cfa5350), with its 182 sample photos. `sha-<commit>` and `<version>`: built from this repository by GitHub Actions, with no sample photos (drop your own photo). |

The `web` server sends the headers that the page needs (`Cross-Origin-Opener-Policy` and
`Cross-Origin-Embedder-Policy`, for the WebAssembly threads). After the pull, the page works with
no network connection.

### Call the reader as an AWS Lambda on your computer

The Lambda base image contains the AWS Runtime Interface Emulator. So the function runs on your
computer, takes the same events as on AWS and prints the same `REPORT` line. These commands need
bash (Linux, macOS or WSL).

```bash
MEM=3008   # the MemorySize to imitate: 128 up to 1,769 x the number of CPUs of your computer
# The memory limit and the CPU share (MemorySize / 1,769 vCPUs) of a Lambda of that size
docker run --rm -d --name vin --memory ${MEM}m --memory-swap ${MEM}m --cpus $(awk "BEGIN {print $MEM / 1769}") \
  -e AWS_LAMBDA_FUNCTION_MEMORY_SIZE=$MEM -p 9000:8080 ghcr.io/prasha0x0/vin-ocr-demo/lambda
sleep 2

# Send photo.jpg (from the Quick start) as base64
printf '{"body_b64": "%s"}' "$(base64 < photo.jpg | tr -d '\n')" > event.json
curl -sS -XPOST localhost:9000/2015-03-31/functions/function/invocations -d @event.json > answer.json
grep -o '"status":"[a-z]*"' answer.json
docker logs vin | grep REPORT
docker rm -f vin
```

The `grep` prints `"status":"ok"`. The `REPORT` line shows the time, for example
`REPORT RequestId: ... Duration: 654.68 ms Billed Duration: 655 ms Memory Size: 3008 MB` (on the
timing machine; your computer gives other times). These times are not comparable with the README's tables: the
benchmark also pinned each run to its own CPUs and used a stand-in (see
[How the numbers are made](#how-the-numbers-are-made)). The first call after the start is a cold
start. Send the same event again to see a warm call. The
emulator always reports `Max Memory Used` as the full MemorySize; it does not measure memory. The
reader's own peak is `maxrss_mb` in the answer's `lambda` field.

The function takes these events, each with one photo (JPEG, PNG or BMP):

| Event | Example |
| ----- | ------- |
| Direct invoke | `{"body_b64": "<the photo in base64>"}` (`image_b64` also works) |
| API Gateway REST API (v1) or HTTP API (v2), proxy integration | the photo as the request body, `"isBase64Encoded": true`. The function then answers `{"statusCode": 200, "headers": {...}, "body": "<the answer JSON>"}`. |
| No photo in the event | the answer `{"message": "send one photo as the request body"}` (status code 400 for API Gateway events) |

To use the image on AWS, copy it to an Amazon ECR repository in your account (`docker tag`, then
`docker push`). Then make a function with `PackageType Image`, architecture `x86_64` and any
MemorySize from 128 MB. Lambda takes images only from ECR. The `lambda` images have one plain
image manifest, so Lambda accepts them. This image was not deployed to real AWS (see
[Limits](#limits)). Settings to choose on AWS:

- **Timeout:** the Lambda default of 3 s is too short. In the stand-in the slowest photo took
  19.5 s at 128 MB, 17.3 s at 192 MB and at most 6.8 s from 256 MB. Use 30 s below 256 MB and
  10 s or more from 256 MB.
- **Photo size:** a synchronous Lambda call takes at most 6 MB, also through API Gateway, and
  base64 makes the photo one third larger. So send photos of at most about 4 MB. The benchmark
  sent photos with a long side of at most 1,600 px. Resize larger photos before you send them:
  it makes the request small and keeps the memory low.
- **API Gateway:** for a REST API (v1), add the photo's media type (for example `image/jpeg`) to
  the binary media types, so that the body arrives in base64. An HTTP API (v2) sends a binary body
  in base64 by itself.

### The answer

The `--batch` command and the Lambda give the same main fields:

| Field | Meaning |
| ----- | ------- |
| `text` (also `vin`) | The identifier, or an empty string |
| `kind` | `vin`, `hin`, `serial` or `other` |
| `status` | `ok`, `review` or `retake` (see [What it is](#what-it-is)) |
| `reason` | Why the reader chose this status, in words |
| `confidence` | 0 to 1, from the recogniser's character scores |
| `checksum_ok` | `true` or `false` for a 17-character VIN (check digit), else `null` |
| `candidates` | Other identifier-like texts on the photo |
| `orientation` | The turn (0, 90, 180 or 270 degrees, clockwise) that made the text read left to right |
| `method` | How the identifier was found, for example `label, below` (below a "VIN" label) |
| `box` | The 4 corners of the identifier, as `[x, y]` pixels of the photo |
| `items` | Every text line read: `text`, `score` (0 to 1) and `box` |

A photo that the reader cannot decode gives the status `retake` with the decoder's error as the
`reason`. `--batch` adds `file`, the time (`ms`, `cpu_ms`, and the time of each stage) and the memory
(`rss_mb`). The Lambda adds `lambda` (`cold`, `init_s`, `maxrss_mb`, `memory_mb`), `timing`,
`orig_size` and the fields of the earlier bench API (`backend`, `reasons`, `vins`, `mean_conf`,
`rotation`, `quality`, `skipped_ocr`), so a client of that API can use it unchanged. `quality`
and `skipped_ocr` are fixed placeholders (`"verdict": "ok"`, `false`): this reader has no quality
gate.

### Problems

| Problem | Fix |
| ------- | --- |
| `port is already allocated` | Another program uses the port. Use another one, for example `-p 8081:8080`, and open http://localhost:8081. |
| `curl` prints nothing, or `Connection refused` | The function had not started. Wait 2 seconds and send the event again. |
| `{"message": "send one photo as the request body"}` | The event had no photo. Check that `event.json` is not empty. |
| The reader is very slow on a Mac | The images are for x86_64. Apple silicon emulates them. |
| `curl: (22) ... 429` when you get the photo | Wikimedia Commons limits downloads. Wait a minute and try again. |

## Results

**In short** (local Lambda stand-in, not real AWS; accuracy on the frozen test split of 156 photos):

- **Accuracy:** 67.3% to 71.2% exact, depending on the MemorySize. From 1,024 MB up the reader
  gets 69.9% exact, and from 1,769 MB 81.4% within one character, with 1 confidently wrong answer
  (0.6%). The best size is 768 MB: 71.2% exact, 1 confidently wrong answer. (The scoreboard picks
  that size on the test split, so 71.2% is the best of 14 results.) The strongest baseline, the
  earlier reader, gets 70.5% (with 1.3% confidently wrong). That is one photo less: the reader
  gets 10 photos right that the earlier reader gets wrong, and 9 the other way (McNemar p = 0.5).
  So the two are about equal on exact answers.
- **By photo source:** the reader is better on the web photos (73.5% to 75.5% against 72.5%) and
  worse on the inspection photos (55.6% to 63.0% against 66.7%). Inspection photos are the real
  use case.
- **Needs a person:** "exact" does not look at the status. The reader answers `ok` on about one
  third of the test photos and sends the other two thirds (64.1% to 66.0%) to a person as
  `review` or `retake`. The earlier reader sends 51.9% to a person, but it is also confidently
  wrong more often (1.3%). The reader is careful, not complete.
- **Speed:** at 3,008 MB the median photo takes 342 ms and the p95 is 1,825 ms. The earlier reader
  takes 3,149 and 7,276 ms, and RapidOCR with PP-OCRv4 models 2,181 and 7,548 ms.
- **Memory:** 97 to 166 MB peak at all sizes. At 2,048 MB and more, the baselines with a neural
  network model peak at 1.2 to 3.6 GB.
- **Cost:** $0.010 to $0.047 per 1,000 photos (256 to 4,096 MB; $0.015 at 128 MB and $0.018 at
  192 MB, which are slower). Tesseract costs $0.018 to $0.042,
  and every other Lambda baseline $0.077 or more.
- **Small Lambdas:** it works at 128 MB (slowest photo 18.9 s, cold start 1.4 s). At 256 MB the
  slowest photo took 5.7 s, over the 5 s target.
- **Large photos:** the reader checks a photo's size before it decodes it. A photo too large for
  the MemorySize is decoded at a smaller scale (JPEG) or answers `retake`, instead of running out
  of memory.
- **Not met:** the reader does not beat every baseline on every measure. See
  [What is not met yet](#what-is-not-met-yet).

The scoreboard compares the reader with 8 baselines. Each engine ran as a container Lambda in the
same local stand-in, with the CPU share and the memory limit of a real Lambda (see
[How the numbers are made](#how-the-numbers-are-made)). The HTTP service ran on its own servers.
The full output is in [`SCOREBOARD.md`](SCOREBOARD.md). You can make it again from the runs in this
repository (see [Verify it yourself](#verify-it-yourself)).

### Against every baseline

| System | MemorySize | Exact | Confidently wrong | Needs a person | p50 ms | p95 ms | Peak RSS MB | Cost per 1,000 photos |
| ------ | ---------- | ----- | ----------------- | -------------- | ------ | ------ | ----------- | --------------------- |
| **This reader** | **768** | **71.2%** | **0.6%** | **65.4%** | **784** | **3,784** | **132** | **$0.020** |
| **This reader** | **3,008** | **69.9%** | **0.6%** | **64.1%** | **342** | **1,825** | **165** | **$0.033** |
| Earlier reader (Python, RapidOCR, rules) | 3,008 | 70.5% | 1.3% | 51.9% | 3,149 | 7,276 | 1,239 | $0.176 |
| RapidOCR 3.10, PP-OCRv4 models | 3,008 | 53.2% | 3.2% | 84.0% | 2,181 | 7,548 | 3,050 | $0.142 |
| RapidOCR 3.10, default models | 3,008 | 51.9% | 1.9% | 87.8% | 2,862 | 7,251 | 2,412 | $0.157 |
| PaddleOCR 3.8 | 3,008 | 57.7% | 2.6% | 82.7% | 1,685 | 8,343 | 2,799 | $0.153 |
| docTR (OnnxTR 0.10) | 3,008 | 23.1% | 1.3% | 97.4% | 1,592 | 3,277 | 2,380 | $0.090 |
| EasyOCR 1.7 | 3,008 | 20.5% | 1.3% | 97.4% | 2,389 | 14,325 | 3,022 | $0.309 |
| Tesseract 5.5 | 3,008 | 14.1% | 0.0% | 98.7% | 358 | 1,391 | 160 | $0.029 |
| An existing HTTP OCR service (anonymised) | 3,008 (reported) | 35.9% | 19.2% | 69.9% | 922 | 2,982 | 1,226 | $0.058 |

- **Exact:** the answer is the same as the label. For a photo with no identifier, "exact" means
  that the reader gave no `ok` answer.
- **Confidently wrong:** the status is `ok`, but the answer is wrong. This is the worst result,
  because nobody checks it.
- **Needs a person:** the status is `review` or `retake`, or there is no answer (the scoreboard's
  `retake` column). "Exact" counts a correct text with any status.
- **p50, p95:** warm handler time (Lambda REPORT `Duration`) over all 516 photos.
- **Cost:** AWS Lambda x86_64 prices of us-east-1 for the mean billed time, plus the request price.
- The reader is shown at 768 MB and at 3,008 MB. The scoreboard picks the 768 MB run as the one
  closest to beating every baseline. This pick looks at the test results, so the 768 MB row is
  the reader's best case. 3,008 MB is the size of the baselines in this table.
- The `SCOREBOARD.md` table also gives the exact rate of each photo source (`inspection`, `web`).
- Each baseline is shown at 3,008 MB. `SCOREBOARD.md` has every size that was measured (for
  example the earlier reader at 512, 2,048 and 4,096 MB).

### Against the original baseline reader (RapidOCR with PP-OCRv4 models)

The first baseline of this project was RapidOCR with PP-OCRv4 models in a container Lambda. It was
measured once on real AWS Lambda (x86_64, 110 photos for each size, one cold start), before this
project. Those numbers come from that report. They are the reference table in
[`config/acceptance.json`](config/acceptance.json); there are no run files for them. The same
reader was then measured again in the stand-in, on the same photos as this reader.

| MemorySize | Measurement | p50 | p95 | Peak memory | Cost per 1,000 | Cold start | Exact (test) |
| ---------- | ----------- | --- | --- | ----------- | -------------- | ---------- | ------------ |
| 2,048 MB | RapidOCR PP-OCRv4, real AWS | 2.6 s | 5.1 s | 1.26 GB | about $0.10 | 9.4 s (1 sample) | not measured |
| | RapidOCR PP-OCRv4, stand-in | 3.5 s | 11.1 s | 2.04 GB | $0.150 | 7.4 s | 53.2% |
| | **This reader, stand-in** | **0.39 s** | **2.2 s** | **0.13 GB** | **$0.027** | **0.49 s** | **69.9%** |
| 3,008 MB | RapidOCR PP-OCRv4, real AWS | 1.9 s | 3.5 s | 1.29 GB | about $0.10 | | not measured |
| | RapidOCR PP-OCRv4, stand-in | 2.2 s | 7.5 s | 3.05 GB | $0.142 | 5.4 s | 53.2% |
| | **This reader, stand-in** | **0.34 s** | **1.8 s** | **0.17 GB** | **$0.033** | **0.47 s** | **69.9%** |
| 4,096 MB | RapidOCR PP-OCRv4, real AWS | 2.1 s | 3.8 s | 1.21 GB | about $0.15 | | not measured |
| | RapidOCR PP-OCRv4, stand-in | 1.4 s | 5.0 s | 2.85 GB | $0.130 | 4.4 s | 53.2% |
| | **This reader, stand-in** | **0.34 s** | **1.9 s** | **0.17 GB** | **$0.047** | **0.56 s** | **69.9%** |

At each size, the reader's median is 4 to 9 times shorter than RapidOCR's (stand-in against
stand-in) and 5 to 7 times shorter than RapidOCR's real AWS median. Its peak memory is about 6% of
RapidOCR's in the stand-in (10% to 14% of the real AWS peak), and its cost is at most one third.

- The real AWS rows used other photos (110 for each size) and other code to measure. Compare them
  with care. The stand-in rows used the same 516 photos and the same method for both readers.
- Peak memory: on real AWS it is Lambda's `Max Memory Used`; in the stand-in it is the process's
  own peak (`ru_maxrss`).
- RapidOCR's p95 in the stand-in is higher than on real AWS. The photo sets are different, so this
  comparison cannot tell how much of the gap comes from the photos and how much from the CPU.

### Results by MemorySize

All sizes of this reader, one image (`vin-cand:7cfa5350`), in the stand-in:

| MemorySize | vCPU share | Tier | p50 ms | p95 ms | Slowest ms | Cold start ms | Peak RSS MB | Exact (test) | Cost per 1,000 |
| ---------- | ---------- | ---- | ------ | ------ | ---------- | ------------- | ----------- | ------------ | -------------- |
| 128 | 0.07 | lite, 29 s | 6,063 | 13,861 | 18,945 | 1,424 | 97 | 67.9% | $0.0150 |
| 192 | 0.11 | lite, 29 s | 4,265 | 12,561 | 17,469 | 1,020 | 98 | 67.3% | $0.0183 |
| 256 | 0.14 | lite, 5 s | 2,203 | 3,741 | 5,668 | 1,392 | 122 | 68.6% | $0.0098 |
| 320 | 0.18 | lite, 5 s | 1,733 | 2,981 | 6,411 | 1,341 | 127 | 68.6% | $0.0097 |
| 384 | 0.22 | lite, 5 s | 1,437 | 2,670 | 5,451 | 987 | 126 | 68.6% | $0.0098 |
| 512 | 0.29 | lite + retry | 1,259 | 3,862 | 6,748 | 886 | 129 | 69.2% | $0.0146 |
| 640 | 0.36 | lite + retry | 968 | 3,947 | 5,299 | 748 | 129 | 69.9% | $0.0180 |
| 768 | 0.43 | lite + retry | 784 | 3,784 | 6,043 | 709 | 132 | 71.2% | $0.0195 |
| 1,024 | 0.58 | mid | 711 | 3,736 | 6,296 | 568 | 132 | 69.9% | $0.0243 |
| 1,536 | 0.87 | mid | 447 | 3,012 | 5,192 | 490 | 129 | 69.9% | $0.0273 |
| 1,769 | 1.00 | full | 396 | 2,384 | 3,606 | 512 | 133 | 69.9% | $0.0249 |
| 2,048 | 1.16 | full | 386 | 2,223 | 3,237 | 490 | 133 | 69.9% | $0.0273 |
| 3,008 | 1.70 | top, 2 workers | 342 | 1,825 | 3,481 | 470 | 165 | 69.9% | $0.0330 |
| 4,096 | 2.31 | top, 2 workers | 344 | 1,923 | 3,519 | 559 | 166 | 69.9% | $0.0471 |

- **Speed scales with the CPU share.** The median falls from 6.1 s at 128 MB to 0.34 s at
  3,008 MB, and the p95 from 13.9 s to 1.8 s. 4,096 MB is not faster than 3,008 MB: it has the
  same 2 workers.
- **Accuracy scales a little.** On the test split it rises from 67.3-68.6% (128 to 384 MB) to
  69.9% from 1,024 MB, with a peak of 71.2% at 768 MB. On the dev split it rises from 76.9% to
  81.5% (see [Memory tiers](#memory-tiers)). Within one character, the test rate is 76.3% to
  81.4%, and 81.4% from 1,769 MB. With 156 test photos, one photo is 0.6 points, so the steps
  between sizes are small.
- **Cost** is lowest at 256 to 384 MB ($0.010 per 1,000) and grows with the size, because the
  price grows faster than the time falls.
- **Memory** stays at 97 to 133 MB with one worker. Two workers (3,008 MB and more) need about
  33 MB more.
- **Slowest photo:** the 5 s target applies to 256 MB, and this run misses it (5.7 s). The reading
  work below 512 MB is the same as in the earlier engine version, whose run had 4.9 s; the slowest
  photo's time varies from run to run. From 320 to 1,536 MB the slowest photo takes 5.2 to 6.7 s.
  From 1,769 MB it takes at most 3.6 s.

### What is not met yet

The scoreboard's `--check` compares the reader (768 MB run) with each baseline run on each
measure, and checks fixed targets. 25 checks fail, plus 4 that fail in this public copy only:

- **Confidently wrong:** the 768 MB run has 1 confidently wrong answer (0.6%). Tesseract has none,
  and docTR at 1,536 MB, EasyOCR at 2,048 MB and the earlier reader at 512 MB also have 0.6%. A tie
  fails the check. (The exact rate passes against every baseline. Against the earlier reader it is
  71.2% against 70.5%, one photo, which is not a significant difference.)
- **Tesseract is faster.** At 2,048 to 4,096 MB its p50 (358 to 405 ms) and p95 (1,391 to
  1,636 ms) are lower than those of the 768 MB run (784 and 3,784 ms). At 192 MB it is also
  cheaper ($0.018 against $0.020 per 1,000). But Tesseract reads only 14.1% of the photos exactly.
- **The HTTP service** has a lower p95 (2,982 ms against 3,784 ms). The reader's p50 (784 against
  922 ms) and cold start (709 against 720 ms) are lower. The reader at 1,536 MB and more has a
  lower p95 too (3,012 ms and less).
- **docTR** at 4,096 MB has a lower p95 (2,559 ms) than the 768 MB run. At 3,008 MB its p95
  (3,277 ms) is lower by too little to show a difference. The reader at 1,769 MB and more has a
  lower p95 (2,384 ms and less).
- **The real AWS reference** of RapidOCR at 3,008 MB has a p95 of 3,500 ms, lower than the 768 MB
  run's 3,784 ms. The reader at 3,008 MB has 1,825 ms.
- **The targets at 3,008 MB:** exact 69.9% is below the best baseline (70.5%), and 1 confidently
  wrong answer is more than the best baseline's 0.
- **The stretch targets:** at 256 MB or less, the slowest photo should take at most 5 s (128 MB:
  18.9 s, against its own 29 s limit; 256 MB: 5.7 s) and exact should reach 70.5% (67.9%). Half
  of the best baseline for p95 and cost (at most 696 ms and $0.009 per 1,000) is not met:
  3,784 ms and $0.020 at 768 MB; the lowest cost is $0.010 at 320 MB.
- **Labels:** the check "every label checked by 2 people" is deferred, because people have not
  verified the labels yet.
- In this public copy, 4 more checks fail by design, because the photos are not in the repository:
  "photo set complete", and "every photo read" in the 3,008 MB target and in the two 128 MB
  stretch targets.

## Memory tiers

A Lambda gets CPU in proportion to its MemorySize: 1 vCPU at 1,769 MB. The reader reads
`AWS_LAMBDA_FUNCTION_MEMORY_SIZE` and chooses its work from it. You do not set anything.

| MemorySize | Tier | Work guard limit | Extra work | ONNX Runtime | Workers | Dev exact (363 photos) |
| ---------- | ---- | ---------------- | ---------- | ------------ | ------- | ---------------------- |
| 128, 192 MB | lite | 29 s | none | minimal build, ORT-format models | 1 | 77.7% (128) |
| 256-511 MB | lite | 5 s | none | release build | 1 | 76.9% (256) |
| 512-1,023 MB | lite | 5 s | retry of weak or known-wrong answers at 1,280 px (960 px when only that fits) | release | 1 | 79.3% (512), 81.0% (768) |
| 1,024-1,768 MB | mid | 5 s | larger step limits, retry at 1,280 px | release | 1 | 81.3% (1,024) |
| 1,769-2,653 MB | full | 5 s | no step limits, retry at 1,280 px, zoom on weak answers | release | 1 | 81.5% |
| 2,654 MB and more | top | 5 s | as full | release | 2; 3 from 4,423 MB; 4 from 6,192 MB | 81.5% |

Measured sizes: 128 to 4,096 MB. The reader runs at larger sizes too, but they were not measured.

- **Work guard:** the reader counts the work of each step (detector pixels, recogniser columns).
  Before an optional step, it adds the step's estimated work. It skips the step if the total does
  not fit the time limit at this MemorySize. The limit is an estimate (a time per work unit,
  fitted at 256 MB), not a hard limit: from 256 to 1,536 MB the slowest photo took 5.2 to
  6.7 s. Lambda's own deadline for the call also limits the guard. The count does not depend on the machine's speed, so the same photo gets the same
  work. With the same build on the same type of CPU it also gets the same answer.
- **Dev numbers:** the column "Dev exact" comes from dev runs that are not in this repository.
- **Workers** follow the CPU share: `floor(MemorySize / 1769 + 0.5)`, at most 4 and at most the
  visible cores. Each worker is an ONNX Runtime session with one thread. The answer does not depend on
  the number of workers.
- **128 and 192 MB** get a 29 s limit (the API Gateway limit) instead of 5 s, so their work budget
  is larger than at 256 MB. This is why 128 MB reads more dev photos correctly than 256 MB
  (77.7% against 76.9%). On the test split the two differ by one photo the other way (67.9%
  against 68.6%).
- **Memory:** the image uses jemalloc, and the ONNX Runtime memory arena is off. A photo is
  decoded only when its decode fits a budget of 3/4 of (MemorySize - 96 MB), at least 16 MB; a
  larger JPEG is decoded at 1/2, 1/4 or 1/8 of its size, and any other larger photo answers
  `retake` ("photo too large to decode in this memory size").
- The dev numbers come from the dev split, on a dev machine. They were used to tune the reader.
  Use the test split results above to compare systems. The dev runs use 363 photos: the 360 dev
  photos of the split and the 3 source photos of wide-shot copies (see
  [`docs/RESULTS.md`](docs/RESULTS.md)).

## How it works

```mermaid
flowchart TD
    A["Photo: JPEG, PNG or BMP"] --> B["Decode, EXIF turn, shrink to 2,000 px"]
    B --> C["Detector PP-OCRv6 tiny at 768 px, in bands of 256 rows"]
    C --> D["Boxes: DB post-processing, minimum-area rectangles"]
    D --> O{"Text runs up or down?"}
    O -- yes --> P["Orientation probe: read 6 lines both ways, turn the photo"] --> C
    O -- no --> E["Cut each line as a 48 px strip"]
    E --> F["Recogniser PP-OCRv6 tiny reads every line"]
    F --> G["Recogniser PP-OCRv6 small reads the identifier-like lines again"]
    G --> H["Rules: label words, VIN, HIN and serial shapes, check digit, maker codes"]
    H --> I{"Strong answer?"}
    I -- yes --> Z["Answer: text, kind, status, reason, box, every line"]
    I -- no --> J["Extra passes, if the tier and the work guard allow them:<br>second detector PP-OCRv6 small with CLAHE,<br>retry at 960 or 1,280 px, zoom on the best line"]
    J --> H
```

1. **Decode.** JPEG, PNG or BMP. The reader applies the EXIF orientation and shrinks the photo to
   2,000 px on the long side.
2. **Detect.** PP-OCRv6 tiny finds the text lines at 768 px. Tall photos run in bands of 256 rows,
   which keeps the memory low.
3. **Orientation.** When the text runs up or down, or when the first pass finds no VIN, a probe
   reads the middle of up to 6 lines both ways and turns the photo.
4. **Read.** Each line is cut from the full-size photo as a strip 48 px high. PP-OCRv6 tiny reads
   every strip. PP-OCRv6 small reads again the strips that look like an identifier (6 or more
   letters and digits). Both recognisers have their output cut from 18,710 classes to 71.
5. **Choose.** The rules find the identifier: a label word with its value, a 17-character VIN
   (with the check digit of 49 CFR 565.15), a 12-character HIN (33 CFR 181.25), or a serial. The
   rules repair one misread character when the check digit then passes.
6. **Status.** `ok` needs proof: a valid check digit where it is mandatory, or a label with a
   high score. A serial, HIN or chassis number has no check, so it is `review`.
7. **Extra passes.** Only for weak answers, and only when the tier and the work guard allow them:
   a second detector, a retry at a larger input, and a zoom on the best line.

Every step, with all its numbers: [`extract/vin/PIPELINE.md`](extract/vin/PIPELINE.md). The
identifier formats and their sources: [`extract/vin/REQUIREMENTS.md`](extract/vin/REQUIREMENTS.md).

## Run it yourself

All steps run on a Linux x86_64 machine (or WSL 2). They were tested on Ubuntu 24.04 (steps 1, 4
and 5, with a new Rust toolchain from rustup) and on Debian 13 (step 2).

| You need | Tested version | For |
| -------- | -------------- | --- |
| git, curl, tar, a C compiler (`build-essential`) | as in Ubuntu 24.04 | all steps |
| [Rust](https://rustup.rs/) (stable, from rustup) | 1.100 | steps 1 and 5 |
| [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 by itself) | 0.13 | steps 1 and 5 |
| Python 3.10 or later | 3.13 | step 4 and the checks |
| Docker | 26.1 | step 2 |
| Node.js | 22.21 | step 5 |

Get the code:

```bash
git clone https://github.com/Prasha0x0/vin-ocr-demo.git
cd vin-ocr-demo
```

### 1. Build the engine and read photos

```bash
# Models: download PP-OCRv6 from the RapidOCR mirror (SHA-256 checked), cut the recognisers to 71 classes
uv run --python 3.12 --with numpy --with onnx python extract/vin/make_models.py \
  --out extract/vin/models --tags det_v6tiny det_v6small rec_v6small rec_v6tiny

# ONNX Runtime 1.32 (the release library; the engine loads it at run time)
curl -sSfL https://github.com/microsoft/onnxruntime/releases/download/v1.32.0/onnxruntime-linux-x64-1.32.0.tgz | tar -xz -C /tmp

# The command-line reader (about 1 to 2 minutes on 8 cores)
cargo build --locked --release -p vinread --manifest-path extract/vin/rs/Cargo.toml

# Tell the reader where the library and the models are
export ORT_DYLIB_PATH=/tmp/onnxruntime-linux-x64-1.32.0/lib/libonnxruntime.so VIN_MODELS=extract/vin/models

# Read photos: one JSON line per photo (copy photo.jpg of the Quick start into this folder,
# or give the paths of your own photos)
extract/vin/rs/target/release/vinread --batch photo.jpg
```

Run these commands from the repository folder: `VIN_MODELS` is a relative path.

`extract/vin/models/` then holds `det_v6tiny.onnx`, `det_v6small.onnx`, `rec_v6tiny.onnx` and
`rec_v6small.onnx`, and the recognisers' `.chars` files. The reader writes its start-up line to
stderr (for example `init 0.483 s, rss 91.6 MB, backend ort`) and one JSON line per photo to
stdout. For the Quick start photo (the photo of the screenshot above) the line starts like this:

```json
{"file":"photo.jpg","text":"YV3U1W124NA207687","kind":"vin","status":"ok","checksum_ok":true,"reason":"17 characters after a VIN label, check digit valid", ...}
```

(The fields are shown here in this order for reading; the reader writes them in alphabetical
order.) [The answer](#the-answer) explains every field.

Without a MemorySize the reader runs the full tier on all visible cores, with no work guard. To
try a tier, set the MemorySize, for example `AWS_LAMBDA_FUNCTION_MEMORY_SIZE=256`. The tuning
settings are `VIN_<NAME>` environment variables, listed in `extract/vin/rs/core/src/cfg.rs`. You do
not need any of them. The run-time paths (`VIN_MODELS`, `ORT_DYLIB_PATH`, `VIN_ORT_MIN_DYLIB`,
`VIN_MODEL_EXT`, `VIN_BACKEND`) and the memory allocator (`LD_PRELOAD`, `MALLOC_CONF`) are set by
`extract/vin/lambda/Dockerfile.rs`.

### 2. Build the Lambda image and run it locally

The build takes 25 minutes to 1 hour on 4 cores (24 minutes on a GitHub Actions runner), because it compiles a minimal ONNX Runtime with only
the models' operators (for 128 and 192 MB). It downloads the models itself. Docker reports the
image as 215 to 430 MB, depending on the Docker version and storage driver (the scoreboard's
`pkg` column shows 427.2 MB, as measured on the timing machine).

```bash
# --provenance=false: one plain image manifest, which AWS Lambda accepts
docker build --provenance=false -f extract/vin/lambda/Dockerfile.rs -t vin-cand-rs .

# Run the function with the memory limit and the CPU share of a 1,769 MB Lambda
docker run --rm -d --name vin --memory 1769m --memory-swap 1769m --cpus 1.0 \
  -e AWS_LAMBDA_FUNCTION_MEMORY_SIZE=1769 -p 9000:8080 vin-cand-rs

# Send a photo as base64 (the image contains the AWS Runtime Interface Emulator)
printf '{"body_b64": "%s"}' "$(base64 -w0 photo.jpg)" > event.json
curl -s -XPOST localhost:9000/2015-03-31/functions/function/invocations -d @event.json
docker logs vin | grep REPORT     # duration and billed duration
docker rm -f vin
```

The answer has the Lambda fields of [The answer](#the-answer). The `REPORT` line looks like
`REPORT RequestId: ... Duration: 1237.63 ms Billed Duration: 1238 ms Memory Size: 1769 MB`.
The events and the deployment to AWS are in
[Call the reader as an AWS Lambda](#call-the-reader-as-an-aws-lambda-on-your-computer).

`extract/vin/lambda/rie_smoke.sh <image> <MemorySize> <photo folder>` runs every photo of a folder
at one MemorySize, with the CPU share and the memory limit of Lambda and no network. This proves
that the models are in the image. Set `LOCK=none` to run it without a timing lock.

To skip the build, pull the measured image and use its name in place of `vin-cand-rs`:
`ghcr.io/prasha0x0/vin-ocr-demo/lambda:7cfa5350` (see
[Container images](#container-images)).

### 3. Measure in the Lambda stand-in

[`docs/BENCHMARK.md`](docs/BENCHMARK.md) tells how to start fakecloud with the CPU wrapper and how
to measure an image with `tools/standin_bench.py`. The baseline images come from
`lambda/Dockerfile` (one image per engine, `--build-arg ENGINE=...`) and
`prior/pc-reader/lambda/Dockerfile` (the earlier reader).

You need photos for this step. The 68 Wikimedia Commons photos are one command away:
`python3 tools/web_photos.py download mydata/web`. Then give `mydata` as the photo folder
(`standin_bench.py` looks for `web/` and `inspection/` in it). The inspection photos are private. Give `standin_bench.py` the option `--runs-dir /tmp/my-runs`:
without it, the new run goes into `measurements/runs/`, and the scoreboard check of
[Verify it yourself](#verify-it-yourself) then no longer gives the published report.

### 4. Run the scoreboard

The scoreboard needs only Python 3.10 or later (no packages):

```bash
python3 tools/scoreboard.py                                          # table of every run
python3 tools/scoreboard.py --auto --check --report /tmp/SCOREBOARD.md  # judge the reader against every baseline
```

It takes a few minutes (the paired bootstrap intervals). The last line is the verdict:
`NOT MET: 29 of 342 checks failed` (see [What is not met yet](#what-is-not-met-yet)).

The tests of the scoreboard, the run format and the evaluation use made-up data, so they need no
photos:

```bash
uv run --python 3.12 --with pytest pytest tests/
```

They end with a line such as `19 passed in 0.24s`. The engine's own tests are Rust tests:
`cargo test --locked --release --manifest-path extract/vin/rs/Cargo.toml`.

### 5. Build and serve the browser demo

You need the models of step 1, the `wasm32-unknown-unknown` Rust target and the `wasm-bindgen`
CLI of the version in `extract/vin/rs/Cargo.lock` (0.2.130).

```bash
# The Rust core as WebAssembly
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

The build prints `included the WebAssembly handler from .../extract/vin/rs/pkg` and a line such as
`dist: 43 files, 141.5 MiB`. Open http://localhost:8080 and drop a photo on the page.
`browser/make_samples.py` makes the sample gallery from a folder of photos with their credits.

With only Docker, one command does all of step 5 (the reader's models included) and makes the
`web` image: `docker build -f docker/web.Dockerfile -t vin-ocr-web .`, then
`docker run --rm -p 8080:8080 vin-ocr-web`. The build prints the same `dist: 43 files, 141.5 MiB`
line. It took 6 minutes on 8 cores.

### 6. Deploy the demo to Cloudflare Pages

You need a free Cloudflare account. Give your own project name in place of `my-vin-demo`; the
site is then `https://my-vin-demo.pages.dev/`. Run these commands in `demo/` (step 5 ends there).

```bash
npx wrangler login
npx wrangler pages project create my-vin-demo --production-branch main
npx wrangler pages deploy dist --project-name my-vin-demo --branch main
```

The build checks the limits of Cloudflare Pages (25 MiB a file, fewer than 20,000 files). It writes
the `_headers` file for cross-origin isolation (WebAssembly threads need it).

## Verify it yourself

What you can check with the files in this repository:

- every number of the scoreboard, made again from the published answers and times of every run;
- the reader's answers on the 68 Wikimedia Commons photos (18 of them are in the test split);
- that the published image is the measured image, and that this repository builds the same
  engine;
- that no customer data is in the repository.

What you must take on trust: the times themselves (they come from the timing machine), the
answers on the 177 inspection photos (redacted), the real AWS table of the original baseline and
the dev numbers.

### Make the scoreboard again from the published runs

```bash
python3 tools/scoreboard.py --auto --check --report /tmp/SCOREBOARD.md
diff <(sed "s#$(pwd -P)/##g" /tmp/SCOREBOARD.md) SCOREBOARD.md && echo "same as SCOREBOARD.md"
```

Run it from the repository root. The scoreboard writes the full paths of your folders, so `sed`
removes your folder name first. Every line must then be the same, and the command prints
`same as SCOREBOARD.md`. The numbers in this README come from that output.

### Read the public photos with your own build

68 of the web photos are on Wikimedia Commons. `tools/web_photos.py` downloads them (one request a
second, about 3 minutes) and scores the reader's answers against the published labels:

```bash
python3 tools/web_photos.py download photos

# Read them with the measured image (no build needed) ...
docker run --rm -v "$PWD:/w" --entrypoint sh ghcr.io/prasha0x0/vin-ocr-demo/lambda:7cfa5350 \
  -c '/var/runtime/bootstrap --batch /w/photos/*.jpg' > my_results.jsonl
# ... or with your own build of step 1
extract/vin/rs/target/release/vinread --batch photos/*.jpg > my_results.jsonl

python3 tools/web_photos.py score my_results.jsonl
```

The score prints the exact rate for all 68 photos and for the test split, then each photo that is
not exact. With the image and with the engine of this repository the first lines are:

```
 all: 68 labelled web photos, exact 39 (57.4%), confidently wrong 0 (0.0%)
test: 18 labelled web photos, exact 10 (55.6%), confidently wrong 0 (0.0%)
```

These 68 photos are the hardest part of the set (old engine and machine plates with short
serials), so the rate is lower than on all photos. Compare with the published run on the same
photos:

```bash
python3 tools/web_photos.py score measurements/runs/standin-fc-cand-7cfa5350-1769/results.jsonl --only photos
```

The published run reads 42 of the 68 exactly (61.8%). Your copies come from the Commons API and
are 1,600 px wide. The benchmark's copies had a long side of at most 1,600 px, so the upright
photos differ in size, and a few answers differ. To look at
one photo in a published run:

```bash
grep '"web/vin_plate_023.jpg"' measurements/runs/standin-fc-cand-7cfa5350-1769/results.jsonl | head -c 300
```

The other 271 web photos come from two Roboflow Universe datasets. Their links are in
`data/web_photo_credits.csv`.

### Check that the published image is the measured image

Every run of the reader records the digest of the image that it measured. Pull the image by that
digest. Docker checks every byte of the image against the digest, so the pull fails if the image
is different.

```bash
grep -h '"image_id"' measurements/runs/standin-fc-cand-7cfa5350-*/run.json | sort | uniq -c
docker pull ghcr.io/prasha0x0/vin-ocr-demo/lambda@sha256:70f1e0107ecc05a9e46edefffcbc83523a3051b15e7cb4d9e60bc7f4934d5e9d
```

The first command prints one line: all 14 runs measured the image
`sha256:70f1e0107ecc05a9e46edefffcbc83523a3051b15e7cb4d9e60bc7f4934d5e9d`. The pull then
succeeds and prints the same digest. (The timing machine used Docker's containerd image store.
There the image ID is the digest of the image manifest, so the registry knows the image by the
same digest.)

### Check that this repository builds the measured engine

The tag `7cfa5350` is the hash of the engine's sources when they were measured. The sources in
this repository differ from them only in comments (the names of internal machines and files are
replaced), so their hash is different. Two checks link this repository to the measured image.

First, GitHub Actions built the `1.1.0` images from this repository
(`.github/workflows/images.yml`), and GitHub signed a record of each build: the repository, the
commit and the build file. Check it with the [GitHub CLI](https://cli.github.com/) (it needs
`gh auth login` first). The hand-pushed tags (`latest`, `7cfa5350`, `1c5ef901`, `2026-12-14`) have no such
record; the digest check above covers the measured image.

```bash
gh attestation verify oci://ghcr.io/prasha0x0/vin-ocr-demo/lambda:1.1.0 --repo Prasha0x0/vin-ocr-demo
```

It exits with status 0 and reports that the verification succeeded. Add `--format json` to see
the signed record: the repository, the tag `v1.1.0`, its commit and `images.yml`. Use `web` in
place of `lambda` to check the demo image.

Second, the `1.1.0` image gives the same answers as the measured image. With the 68 photos of
[Read the public photos](#read-the-public-photos-with-your-own-build):

```bash
for t in 7cfa5350 1.1.0; do
  docker run --rm -v "$PWD:/w" --entrypoint sh ghcr.io/prasha0x0/vin-ocr-demo/lambda:$t \
    -c '/var/runtime/bootstrap --batch /w/photos/*.jpg' 2>/dev/null \
    | python3 -c 'import json, sys; [print(d["file"], d["text"], d["status"], d["reason"]) for d in map(json.loads, sys.stdin)]' > answers-$t.txt
done
wc -l answers-*.txt
diff answers-7cfa5350.txt answers-1.1.0.txt && echo "same answers"
```

`wc` shows 68 lines in each file (if not, the photos are missing or a pull failed). Then the
command prints `same answers`.

### Check that no customer data is published

The inspection photos (177) are customer data. They are not in this repository, and no text read
from them is in it. You can check this:

```bash
git ls-files | grep -iE '\.(jpe?g|png|heic|bmp)$'          # only assets/demo.jpg
grep -c '^inspection/' measurements/labels/truth.csv         # 177 rows, opaque ids
grep '^inspection/' measurements/labels/truth.csv | cut -d, -f2 | sort | uniq -c   # only XXXXXXXXXXXX, ? or empty
grep -c '"redacted": true' measurements/runs/standin-fc-cand-7cfa5350-1769/results.jsonl   # 181: every call on an inspection photo (177 photos; 4 were sent twice, for the cold starts)
```

In each run, an inspection photo has an opaque id (`inspection/insp_<hash>.jpg`). Its answer is a
stand-in value that gives the same scoreboard result (exact, within one edit, wrong or none)
against the stand-in label `XXXXXXXXXXXX`. Times, memory, status and kind are kept. The texts read
from the photo, the candidates and the reason are removed.

## How the numbers are made

- **Stand-in:** [fakecloud](https://github.com/faiscadev/fakecloud) 0.52.0 runs each container
  Lambda in Docker. A wrapper (`tools/fakecloud_cpu_docker.sh`) gives each function container
  `MemorySize / 1769` CPUs and `ceil(MemorySize / 1769)` cores from its start, and a memory limit
  of exactly MemorySize. All timed runs (this reader and the baselines) ran on the same 8-vCPU
  Intel Xeon cloud machine. Up to 4 runs ran at once, each on its own vCPUs (the `notes` field of
  each candidate `run.json` names the cores reserved for the run and the runs beside it).
- **Photos:** each photo is sent as an upload page sends it: upright, long side at most 1,600 px,
  JPEG. Every photo once warm, plus 10 cold starts.
- **Accuracy** is scored on the frozen test split only (156 photos: 54 inspection, 102 web). The
  reader was tuned on the dev split only. A change was kept only when both halves of the dev split
  improved or held.
- **Not real AWS.** Real Lambda CPUs can be faster or slower. The stand-in gives every system the
  same conditions, so the comparison holds. The times are not a promise of real Lambda times.

Details: [`docs/BENCHMARK.md`](docs/BENCHMARK.md). Design notes and the measured effect of each
change: [`docs/RESULTS.md`](docs/RESULTS.md).

## Data and labels

- **516 photos:** 177 inspection photos and 339 web photos. The frozen split has 360 dev photos and
  156 test photos.
- **Inspection photos are customer data.** They are not in this repository (see
  [Check that no customer data is published](#check-that-no-customer-data-is-published)).
- **Web photos** are openly licensed (Wikimedia Commons, Roboflow Universe). They are not in this
  repository either. Their source, licence and author are in
  [`data/web_photo_credits.csv`](data/web_photo_credits.csv). Their labels are in
  [`measurements/labels/truth.csv`](measurements/labels/truth.csv).
- **Labels:** multimodal models drafted each label blind, from an anonymised copy of the photo. Two
  further models checked the hard cases and every test label. People have not verified every
  label yet, so treat the accuracy numbers as close, not exact.

## Repository layout

| Path | Contents |
| ---- | -------- |
| `extract/vin/rs/` | The engine (Rust workspace): `core` (pipeline, rules, answer), `cli` (`vinread`: Lambda runtime, `--batch`, `--event`), `wasm` (browser build) |
| `extract/vin/lambda/` | The Lambda image (`Dockerfile.rs`) and the local smoke test |
| `docker/` | The demo image (`web.Dockerfile`) and its web server settings |
| `.github/workflows/images.yml` | Builds both images, pushes them to the GitHub Container Registry and attests their build provenance |
| `extract/vin/make_models.py` | Downloads the PP-OCR models (SHA-256 pinned in `models.sha256`) and cuts the recognisers to 71 classes |
| `extract/vin/PIPELINE.md`, `REQUIREMENTS.md` | Every step of the reader; identifier formats with their sources |
| `extract/vin/reader.py`, `rules.py`, `evaluate.py` | Python reference of the pipeline and the rules; evaluation on a split |
| `lambda/` | The baseline Lambda: one handler and one image for RapidOCR, PaddleOCR, docTR, EasyOCR and Tesseract |
| `prior/pc-reader/` | The earlier reader (Python, a baseline) and its Lambda image |
| `tools/` | Stand-in benchmark, run format, scoreboard, web photo download and score, five-engine OCR tool, augmented-set tools |
| `config/acceptance.json` | The targets that the scoreboard checks |
| `measurements/runs/` | Every measured run (inspection rows redacted) |
| `measurements/labels/` | The labels and the frozen split (inspection rows redacted) |
| `SCOREBOARD.md` | The scoreboard output of the runs in this repository |
| `demo/` | The browser demo (Cloudflare Pages): page, service worker, engines |
| `browser/` | Model and sample preparation for the demo |
| `docs/` | Benchmark method and design results |
| `data/` | Credits of the web photos only (the photos are not in the repository) |
| `assets/` | The screenshot in this README |

## Licenses and credits

- **Code:** MIT License, see [`LICENSE`](LICENSE).
- **Models:** the reader downloads PP-OCRv6 detectors and recognisers by
  [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) (Apache-2.0), in the ONNX form of
  [RapidOCR](https://github.com/RapidAI/RapidOCR) (Apache-2.0). `make_models.py` changes the
  recognisers' output layer. The models are not in this repository. The Lambda image and the demo
  contain them, under Apache-2.0.
- **Run-time libraries:** [ONNX Runtime](https://github.com/microsoft/onnxruntime) and
  onnxruntime-web (MIT), [jemalloc](https://github.com/jemalloc/jemalloc) (BSD-2-Clause),
  [Tesseract.js](https://github.com/naptha/tesseract.js) (Apache-2.0) in the demo.
- **Container images:** the `lambda` image is built on the
  [AWS Lambda base image](https://gallery.ecr.aws/lambda/provided) for Amazon Linux 2023. The
  `web` image is built on [static-web-server](https://github.com/static-web-server/static-web-server)
  (MIT or Apache-2.0). Each image also contains the models and libraries listed above.
- **Baselines:** [RapidOCR](https://github.com/RapidAI/RapidOCR) (Apache-2.0),
  [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) (Apache-2.0),
  [docTR](https://github.com/mindee/doctr) / [OnnxTR](https://github.com/felixdittrich92/OnnxTR) (Apache-2.0),
  [EasyOCR](https://github.com/JaidedAI/EasyOCR) (Apache-2.0),
  [Tesseract](https://github.com/tesseract-ocr/tesseract) (Apache-2.0).
- **Stand-in:** [fakecloud](https://github.com/faiscadev/fakecloud) (see its licence).
- **Web photos:** Wikimedia Commons (CC BY, CC BY-SA, CC0, one licence for each photo) and two
  Roboflow Universe datasets (CC BY 4.0). The author and licence of each photo are in
  [`data/web_photo_credits.csv`](data/web_photo_credits.csv). The demo shows the credit under each
  sample photo.
- **Screenshot** (`assets/demo.jpg`): it shows the photo
  [Volvo BZL Demonstrator BV72 KPF Body and Chassis VIN](https://commons.wikimedia.org/wiki/File:Volvo_BZL_Demonstrator_BV72_KPF_Body_and_Chassis_VIN.jpg)
  by Hullian111 (CC BY-SA 4.0), so the screenshot is also under CC BY-SA 4.0.

## Limits

- **Labels:** models drafted and checked the labels. People have not verified them yet.
- **Test set size:** 156 test photos. A difference of one photo is 0.6 points.
- **Stand-in, not AWS:** the times come from a local stand-in with Lambda's CPU share. The
  comparison is fair, but real Lambda times can differ. This version of the image was not
  deployed to real AWS.
- **Tuned on dev:** the reader was tuned on the dev split. It gets 81.5% exact on dev and 69.9% on
  test (full tier), a drop of about 12 points. The earlier reader drops 3 points (73.6% to 70.5%). So
  part of the dev gain does not carry over to new photos.
- **Cost and cold start:** the cost uses the warm billed time and the request price. It leaves out
  the billed start-up (INIT) time of a cold start and the price of API Gateway. The cold start
  times leave out the time that Lambda needs to get the image from ECR.
- **The checks:** an accuracy check passes on any gain in exact answers (the McNemar p value is
  shown, not used). The p50 and p95 checks need a 95% interval of the difference fully below zero.
  Cold start, memory and cost are compared as single numbers. The 342 checks have no correction
  for many comparisons.
- **Versions:** the images pin ONNX Runtime (its download is checked against its SHA-256), the
  models (SHA-256), the Python packages of the model steps that matter for the answer
  (`onnxruntime`, `rapidocr`) and the Rust crates (`Cargo.lock`, built with `--locked`). They do
  not pin the Rust compiler of the Lambda image (stable from rustup), `numpy` and `onnx` in the
  model step, or the base images by digest.
- **Browser demo:** its times depend on your computer and browser. They are not Lambda times.
- **HEIC:** the Lambda reads JPEG, PNG and BMP. The client must convert HEIC photos.
- **Kinds:** the rules know VINs (17 characters), HINs (12) and labelled serials. A serial with no
  label word and no fixed format is a last-resort answer with the status `review`.
- **Photos not in the repository:** to run the accuracy runs again, you need the photos. 68 web
  photos are one command away (`tools/web_photos.py`). The inspection photos stay private, so
  the runs in this repository are the record of their results.
