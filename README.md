<h1 align="center">VIN / HIN / Serial Plate Reader</h1>

<p align="center">
  <a href="https://vin-ocr-demo.pages.dev/"><img src="assets/readme/hero.png" width="960" alt="Plate reader: 6 times faster, 18 times less memory, 4 times cheaper, 53% to 70% read exactly right and 5 times fewer confident mistakes than the RapidOCR baseline"></a>
</p>

<p align="center">
  One photo of a vehicle, boat or equipment plate in. The identifier out.<br>
  One Rust engine runs as an AWS Lambda container from 128 MB up, and in the browser as WebAssembly.
</p>

<p align="center">
  <a href="https://vin-ocr.prashansa.com.np/">vin-ocr.prashansa.com.np</a> · <a href="https://vin-ocr-demo.pages.dev/">Open the live reader</a> · <a href="https://wia.prashansa.com.np/">Project hub</a> · <a href="https://prashansa.com.np/">Portfolio</a><br>
  <img src="https://img.shields.io/badge/engine-Rust-b7410e" alt="Rust">
  <img src="https://img.shields.io/badge/AWS%20Lambda-from%20128%20MB-ff9900" alt="AWS Lambda from 128 MB">
  <img src="https://img.shields.io/badge/models-PP--OCRv6-blue" alt="PP-OCRv6">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-lightgrey" alt="MIT License"></a>
</p>

## Highlights

- **Better than the RapidOCR baseline on every measure:** accuracy, confident mistakes, speed, memory, cost and
  cold start.
- **Every hard limit of the task is met:** 427 MB image (limit 10 GB), 165 MB memory (limit 3 GB), slowest of
  516 photos 3.5 s (limit 5 s).
- **It knows when it does not know:** 55 of its 56 `ok` answers on the test photos are right.
- **Small and quick to start:** no Python at run time, ready in half a second, runs from 128 MB.
- **The same engine runs in your browser.** [Try it](https://vin-ocr-demo.pages.dev/): your photo does not leave
  your computer.

<p align="center">
  <a href="https://vin-ocr-demo.pages.dev/"><img src="assets/readme/demo.png" width="860" alt="The browser demo reads the stamped VIN MH1JF5121BK495620 on a dirty metal frame, status ok, check digit valid"></a><br>
  <sub>The live demo reads a VIN stamped in a frame. Sample photo by Tugas Akhir (Roboflow), CC BY 4.0.</sub>
</p>

![Image size, peak memory, slowest photo and median photo are all below the limits of the task](assets/readme/limits.png)

![516 photos labelled, 339 openly licensed photos, 9 readers compared, 14 memory sizes, 12,214 altered copies, 342 automatic checks](assets/readme/work.png)

Times and costs come from a local copy of Lambda, not from real AWS. See [Results](#results) and [Limits](#limits).

## What it is

The reader takes one photo of an identifier plate and finds the identifier on it: a VIN (17
characters), a HIN (a boat's 12-character hull number) or a serial number. It applies the format
rules (check digit, maker codes, label words such as "VIN" or "Serial No.") and answers with the
identifier, its kind and a status:

| Status | Meaning |
| ------ | ------- |
| `ok` | Format checks support the reading, for example a matching VIN check digit. Compare it with the plate before relying on it. |
| `review` | The reader found a likely identifier, but it has no proof. A person must look. |
| `retake` | The reader found no identifier. Take the photo again. |

<p align="center">
  <a href="https://vin-ocr.prashansa.com.np/"><img src="assets/site.webp" width="960" alt="Reading steel, the Plate Reader workshop site, with its invented stamped metal plate and film controls."></a>
</p>

## Try it in your browser

Open **https://vin-ocr-demo.pages.dev/** and click a sample photo, or drop your own photo on the
page.

> [!NOTE]
> The demo runs the same Rust engine, compiled to WebAssembly, **on your own computer**. Your photo
> does not leave your computer. It is not the Lambda: the neural networks run on onnxruntime-web, so
> an answer can differ a little, and the times on the page are the times of your browser.

## Quick start

Read a photo on the command line with the Lambda image. You need
[Docker](https://docs.docker.com/get-started/get-docker/) (the download is about 220 MB). From the repository root, read the invented plate used in the film.

Linux, macOS or WSL:

```bash
docker run --rm -v "$PWD:/w" --entrypoint /var/runtime/bootstrap ghcr.io/prasha0x0/vin-ocr-demo/lambda:7cfa5350 --batch /w/site/src/data/plate.jpg \
  2>/dev/null | grep -oE '"(kind|reason|status)":"[^"]*"|"text":"[^"]*","vin"' | sed 's/,"vin"$//'
```

Windows PowerShell:

```powershell
docker run --rm -v "${PWD}:/w" --entrypoint /var/runtime/bootstrap ghcr.io/prasha0x0/vin-ocr-demo/lambda:7cfa5350 --batch /w/site/src/data/plate.jpg 2>$null | ConvertFrom-Json | Format-List text, kind, status, reason
```

The answer on the invented plate:

```text
text   : 0NP7T4KA3R1000017
kind   : vin
status : ok
reason : 17 characters after a VIN label, check digit valid
```

To read your own photos, put them in the same folder: `--batch /w/plate1.jpg /w/plate2.jpg`. In Git
Bash on Windows, put `MSYS_NO_PATHCONV=1` before `docker run`. On a Mac with Apple silicon, add
`--platform linux/amd64` after `docker run` (Docker then emulates the x86_64 processor, which is
slow). To run the demo page on your computer: `docker run --rm -p 8080:8080
ghcr.io/prasha0x0/vin-ocr-demo/web:7cfa5350`, then open http://localhost:8080.

## Deploy it on AWS Lambda

> [!WARNING]
> **This image has not run on real AWS Lambda yet.** Every time and cost in this README comes from
> a local Lambda stand-in with Lambda's CPU share and memory limit (see [Results](#results)). Real
> Lambda times can be shorter or longer. Steps 1 to 4 and the clean-up ran word for word in that
> stand-in ([fakecloud](https://github.com/faiscadev/fakecloud) 0.52.0, AWS CLI 2.44), with one
> change: the stand-in's own registry address in place of `$ECR` in `docker login`, `docker tag`
> and `docker push`. The HTTPS call of step 5 could not run in the stand-in; the function's answer
> to a Function URL event was checked.

You need the [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)
version 2, signed in to your account, and Docker. Lambda takes container images only from Amazon
ECR, so you copy the image to an ECR repository of your own first.

**1. Copy the image to your ECR repository.**

```bash
export AWS_DEFAULT_REGION=us-east-1   # your AWS Region (every command below uses it)
REGION=$AWS_DEFAULT_REGION
TAG=7cfa5350                          # a fixed tag: the measured image
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
ECR=$ACCOUNT.dkr.ecr.$REGION.amazonaws.com

aws ecr create-repository --repository-name vin-ocr-lambda --region $REGION
aws ecr get-login-password --region $REGION | docker login --username AWS --password-stdin $ECR
docker pull --platform linux/amd64 ghcr.io/prasha0x0/vin-ocr-demo/lambda:$TAG
docker tag ghcr.io/prasha0x0/vin-ocr-demo/lambda:$TAG $ECR/vin-ocr-lambda:$TAG
docker push $ECR/vin-ocr-lambda:$TAG
```

Run all the steps in the same terminal: they use `REGION`, `TAG`, `ACCOUNT` and `ECR`.

**2. Make a role for the function** (it only writes logs):

```bash
aws iam create-role --role-name vin-ocr-lambda --assume-role-policy-document \
  '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
aws iam attach-role-policy --role-name vin-ocr-lambda \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
```

**3. Make the function from the image.** Use the architecture `x86_64` (the image is for x86_64
only), MemorySize 1,769 MB and a timeout of 10 s:

```bash
aws lambda create-function --function-name vin-reader --region $REGION \
  --package-type Image --code ImageUri=$ECR/vin-ocr-lambda:$TAG --architectures x86_64 \
  --role arn:aws:iam::$ACCOUNT:role/vin-ocr-lambda --memory-size 1769 --timeout 10
aws lambda wait function-active-v2 --function-name vin-reader --region $REGION
```

If AWS answers that the role cannot be assumed, wait 10 seconds (a new role takes some time) and
send the command again.

- **Environment variables:** set none. Lambda sets `AWS_LAMBDA_FUNCTION_MEMORY_SIZE`, and the
  reader chooses its work from it. The image sets the paths of the models and libraries
  (`VIN_MODELS`, `ORT_DYLIB_PATH`, `VIN_ORT_MIN_DYLIB`, `VIN_MODEL_EXT`, `VIN_BACKEND`,
  `LD_PRELOAD`, `MALLOC_CONF`). Do not change them.
- **Timeout:** the default of 3 s is too short. At 1,769 MB the slowest photo took 3.6 s in the
  stand-in, and a cold start adds about 0.5 s. Below 256 MB, use 30 s.
- **Photo size:** a buffered synchronous Lambda request has a 6 MB payload limit ([quota and calculation](docs/BUILD.md#request-size)), and base64 makes a photo one third larger. Send
  photos of at most about 4 MB. The benchmark sent JPEGs with a long side of at most 1,600 px.
- **Photo types:** JPEG, PNG and BMP. Convert HEIC photos before you send them.

**4. Send a photo.** A direct call takes the photo in base64 in `body_b64`:

```bash
printf '{"body_b64": "%s"}' "$(base64 < site/src/data/plate.jpg | tr -d '\n')" > event.json
aws lambda invoke --function-name vin-reader --region $REGION --payload fileb://event.json answer.json
cat answer.json
```

Inspect the response in `answer.json`. For comparison, the [saved local batch command](site/src/data/read.sh) returned these fields on the invented Quick start plate. The [complete captured output](site/src/data/answer.json) includes three detected text lines. This example has no AWS invocation or cold-start measurements.

```json
{"text": "0NP7T4KA3R1000017", "kind": "vin", "status": "ok", "reason": "17 characters after a VIN label, check digit valid", "confidence": 0.9968, "checksum_ok": true, "box": [[104.8, 225.4], [1493.1, 225.4], [1493.1, 366.5], [104.8, 366.5]], "candidates": []}
```

[The answer](docs/BUILD.md#the-answer) explains every field. An event with no photo gets
`{"message": "send one photo as the request body"}`. A photo that the reader cannot decode gets
the status `retake`. If the reader fails on a photo, the call ends with the error type
`Runtime.HandlerPanic`, and the next call works as usual.

**5. Optional: a Function URL (HTTPS).** With a Function URL, an API Gateway HTTP API or a REST API
proxy integration, send the photo as the request body. The function then answers with HTTP 200 and
the answer JSON (HTTP 400 when there is no photo). The commands below make a public URL: anyone who
has the URL can call the function, and you pay for each call. For a private URL, use
`--auth-type AWS_IAM` and sign the requests.

```bash
aws lambda create-function-url-config --function-name vin-reader --region $REGION --auth-type NONE
aws lambda add-permission --function-name vin-reader --region $REGION --statement-id url \
  --action lambda:InvokeFunctionUrl --principal '*' --function-url-auth-type NONE
aws lambda add-permission --function-name vin-reader --region $REGION --statement-id url-invoke \
  --action lambda:InvokeFunction --principal '*' --invoked-via-function-url
URL=$(aws lambda get-function-url-config --function-name vin-reader --region $REGION --query FunctionUrl --output text)
curl -sS --data-binary @photo.jpg -H 'Content-Type: image/jpeg' "$URL"
```

For a REST API (v1), add the photo's media type (for example `image/jpeg`) to the binary media
types, so that the body arrives in base64.

**Choose the MemorySize.** The reader does more work when it gets more CPU. Here p50 is the median warm time, p95 the time by which 95% of warm calls finished, and peak RSS the largest measured resident memory of the process. These are the stand-in
results of four sizes (all 14 sizes are in [docs/SCORES.md](docs/SCORES.md#results-by-memorysize)):

| MemorySize | Exact (test) | p50 | p95 | Slowest photo | Cold start | Cost per 1,000 photos | Use |
| ---------- | ------------ | --- | --- | ------------- | ---------- | --------------------- | --- |
| 320 MB | 68.6% | 1.73 s | 2.98 s | 6.4 s | 1.3 s | $0.0097 | lowest cost |
| 768 MB | 71.2% | 0.78 s | 3.78 s | 6.0 s | 0.7 s | $0.0195 | batch work with no time limit |
| **1,769 MB** | **69.9%** | **0.40 s** | **2.38 s** | **3.6 s** | **0.5 s** | **$0.0249** | **recommended** |
| 3,008 MB | 69.9% | 0.34 s | 1.83 s | 3.5 s | 0.5 s | $0.0330 | the same answers, faster, more cost |

1,769 MB is the smallest size where every photo took less than 5 s, and the first size with all
the reader's work (1 full vCPU). The cost is the Lambda x86_64 price of us-east-1 for the warm
billed time, plus the request price. It leaves out cold starts and API Gateway.

**Delete everything** when you no longer need it:

```bash
aws lambda delete-function --function-name vin-reader --region $REGION
aws ecr delete-repository --repository-name vin-ocr-lambda --force --region $REGION
aws iam detach-role-policy --role-name vin-ocr-lambda --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
aws iam delete-role --role-name vin-ocr-lambda
```

## Results

### It reads far more plates

![Exact reads at 3,008 MB: my first reader 70.5%, final reader 69.9%, PaddleOCR 57.7%, RapidOCR 53.2% and 51.9%, an HTTP OCR service 35.9%, docTR 23.1%, EasyOCR 20.5%, Tesseract 14.1%](assets/readme/accuracy.png)

### It got faster, lighter and cheaper at the same time

![Six measures for the first baseline, my first reader and the final reader](assets/readme/progress.png)

Both readers are steps of this project. The first one, in Python, brought the accuracy from 53% to 70%. The final
one, in Rust, keeps that accuracy (one photo apart), halves the confident mistakes, and at 3,008 MB is 9 times
faster with 7 times less memory and a fifth of the cost.

### It runs on every Lambda size

![Median time for a photo at 14 memory sizes, from 6.06 s at 128 MB to 0.34 s at 3,008 MB. Recommended: 1,769 MB with 0.40 s](assets/readme/memory.png)

### It holds up on bad photos, and the limits are known

![Exact reads after each change of the photo: it holds for shadow, tilt, low contrast and JPEG, and falls for motion blur, covered text and upside-down photos](assets/readme/robustness.png)

### The numbers

The container readers below ran in the same local Lambda stand-in. This image has never run on real AWS. Models drafted the labels and people have yet to verify them. Accuracy is on the frozen test split of 156 photos. Warm timing covers all 516 photos. p50 is the median. p95 is the time by which 95% of warm calls finished. Peak memory is the largest measured resident memory of the process.

| System | MemorySize | Exact | Confidently wrong | Needs a person | p50 | p95 | Peak memory | Cost per 1,000 |
| ------ | ---------- | ----- | ----------------- | -------------- | --- | --- | ----------- | -------------- |
| **This reader** | **1,769 MB** | **69.9%** | **0.6%** | **64.1%** | **0.40 s** | **2.38 s** | **133 MB** | **$0.025** |
| **This reader** | **768 MB** | **71.2%** | **0.6%** | **65.4%** | **0.78 s** | **3.78 s** | **132 MB** | **$0.020** |
| My first reader (Python, RapidOCR, rules) | 3,008 MB | 70.5% | 1.3% | 51.9% | 3.15 s | 7.28 s | 1,239 MB | $0.176 |
| RapidOCR 3.10, PP-OCRv4 models | 3,008 MB | 53.2% | 3.2% | 84.0% | 2.18 s | 7.55 s | 3,050 MB | $0.142 |
| PaddleOCR 3.8 | 3,008 MB | 57.7% | 2.6% | 82.7% | 1.69 s | 8.34 s | 2,799 MB | $0.153 |
| Tesseract 5.5 | 3,008 MB | 14.1% | 0.0% | 98.7% | 0.36 s | 1.39 s | 160 MB | $0.029 |

- **Exact:** at 1,769 MB, 92 matching transcriptions plus 17 correct abstentions give 109/156 (69.9%). An unreadable or identifier-free photo earns credit when the reader withholds a confident answer. The one-edit score is 110 transcriptions within one edit plus the same 17 abstentions, or 127/156 (81.4%). In total 100/156 (64.1%) needed a person. **Confidently wrong:** the
  status is `ok`, but the answer is wrong. **Needs a person:** `review`, `retake` or no answer.
- **Accuracy is about equal to my first reader's** ("the earlier reader" in the documents; one photo apart at 1,769 MB against the earlier reader at 3,008 MB. The one-sided paired McNemar test gives p = 0.676, with 9 wins and 10 losses), with fewer
  confident errors, an 8 times shorter median time at 1,769 MB, about 1/9 of the memory and 1/7 of
  the cost. On inspection photos, the real use case, the reader gets 63.0% exact against 66.7%.
- **The project's own goals are stricter than the task:** beat every reader on every measure, my first one
  included. The scoreboard runs 342 checks: 316 pass, 25 fail and 1 is deferred
  (the labels are not checked by people yet). For example, Tesseract is faster and has no confident
  errors, but reads only 14.1% exactly. In this public copy 4 more checks fail, because the photos
  are not in the repository. Each failure is in
  [docs/SCORES.md](docs/SCORES.md#what-is-not-met-yet).

All baselines, all sizes and the method: [docs/SCORES.md](docs/SCORES.md). The scoreboard output:
[SCOREBOARD.md](SCOREBOARD.md).

## How it works

![Find the text lines, read the characters, check them against the plate rules, look again when the answer is weak. The status is ok, review or retake.](assets/readme/pipeline.png)

1. **Decode** the photo (JPEG, PNG or BMP), apply the EXIF turn, shrink it to 2,000 px.
2. **Detect** the text lines with PP-OCRv6 tiny. A probe turns the photo when the text runs up or
   down.
3. **Read** each line with PP-OCRv6 tiny, and the identifier-like lines again with PP-OCRv6 small.
   The recognisers are cut to the 70 characters that a plate can show.
4. **Choose** the identifier with the rules: label words, the VIN check digit (49 CFR 565.15), the
   HIN format (33 CFR 181.25) and serial shapes. `ok` needs supporting format evidence; a serial or HIN is `review`.
5. **Extra passes** for weak answers (a second detector, a retry at 1,280 px, a zoom), only when
   the MemorySize gives enough CPU. A work guard keeps each photo within a time limit.

The engine is Rust with [ONNX Runtime](https://onnxruntime.ai/), with no OpenCV and no Python at
run time. Every step: [extract/vin/PIPELINE.md](extract/vin/PIPELINE.md). The identifier rules
and their sources: [extract/vin/REQUIREMENTS.md](extract/vin/REQUIREMENTS.md).

## Documentation

| Page | Contents |
| ---- | -------- |
| [docs/BUILD.md](docs/BUILD.md) | Build the engine, the Lambda image and the demo; run the benchmark and the tests; the container images; every field of the answer |
| [docs/SCORES.md](docs/SCORES.md) | All results: every baseline, every MemorySize, what is not met, the memory tiers, how the numbers are made, the data and the labels |
| [docs/VERIFY.md](docs/VERIFY.md) | Check the scoreboard, the public photos, the image digests and that no customer data is published |
| [docs/BENCHMARK.md](docs/BENCHMARK.md) | The Lambda stand-in, the run format and the scoreboard |
| [docs/RESULTS.md](docs/RESULTS.md) | Design decisions and the measured effect of each change |

## Limits

- **Stand-in, not AWS:** all times come from a local stand-in. The image has not run on real AWS;
  the deploy steps ran in the stand-in only.
- **Labels:** models drafted and checked the labels. People have not verified them yet.
- **Small test set:** 156 test photos, so one photo is 0.6 points.
- **Tuned on dev:** at 1,769 MB, the reader scored 69.9% exact on the frozen test split and 81.7% on the development split used for tuning. Both scores include correct abstentions.
- **Most answers go to a person:** about two thirds of the test photos get `review` or `retake`.
  The reader prefers "not sure" to a wrong `ok`.
- **Kinds:** VINs, HINs and labelled serials. A serial with no label and no fixed format gets
  `review` at best.

## Licenses and credits

- **Code:** MIT License, see [LICENSE](LICENSE).
- **Models:** PP-OCRv6 by [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) (Apache-2.0), in
  the ONNX form of [RapidOCR](https://github.com/RapidAI/RapidOCR) (Apache-2.0). They are not in
  this repository; the images contain them.
- **Libraries:** [ONNX Runtime](https://github.com/microsoft/onnxruntime) and onnxruntime-web
  (MIT), [jemalloc](https://github.com/jemalloc/jemalloc) (BSD-2-Clause),
  [Tesseract.js](https://github.com/naptha/tesseract.js) (Apache-2.0) in the demo.
- **Images:** the `lambda` image is built on the
  [AWS Lambda base image](https://gallery.ecr.aws/lambda/provided) for Amazon Linux 2023, the `web`
  image on [static-web-server](https://github.com/static-web-server/static-web-server).
- **Baselines:** RapidOCR, PaddleOCR, [docTR](https://github.com/mindee/doctr) /
  [OnnxTR](https://github.com/felixdittrich92/OnnxTR), [EasyOCR](https://github.com/JaidedAI/EasyOCR)
  and [Tesseract](https://github.com/tesseract-ocr/tesseract) (all Apache-2.0). Stand-in:
  [fakecloud](https://github.com/faiscadev/fakecloud).
- **Pictures of this page:** made from the published measurements with
  `uv run --no-project --with resvg-py python tools/readme_charts.py`.
- **Photos:** Wikimedia Commons and two Roboflow Universe datasets, one licence for each photo in
  [data/web_photo_credits.csv](data/web_photo_credits.csv). The older demo image in `assets/demo.jpg` uses [Hullian111’s chassis plate photograph](https://commons.wikimedia.org/wiki/File:Volvo_BZL_Demonstrator_BV72_KPF_Body_and_Chassis_VIN.jpg) under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
