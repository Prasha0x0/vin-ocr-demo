# Results in full

All numbers on this page come from [`SCOREBOARD.md`](../SCOREBOARD.md) and from the runs in
[`measurements/runs/`](../measurements/runs/). The reader is engine `7cfa5350`, image digest
`sha256:70f1e010...` (the `lambda:7cfa5350` image). [VERIFY.md](VERIFY.md) tells how to make the
scoreboard again from the runs.

> [!IMPORTANT]
> **No number on this page comes from real AWS Lambda**, except the "real AWS" rows of the
> original baseline. The reader and the baselines ran in a local Lambda stand-in with the CPU share
> and the memory limit of a real Lambda (see [How the numbers are made](#how-the-numbers-are-made)).
> This image has not run on real AWS yet.

## Against every baseline

Accuracy is on the frozen test split (156 photos). Times are over all 516 photos.

| System | MemorySize | Exact | Confidently wrong | Needs a person | p50 ms | p95 ms | Peak RSS MB | Cost per 1,000 photos |
| ------ | ---------- | ----- | ----------------- | -------------- | ------ | ------ | ----------- | --------------------- |
| **This reader** | **768** | **71.2%** | **0.6%** | **65.4%** | **784** | **3,784** | **132** | **$0.020** |
| **This reader** | **1,769** | **69.9%** | **0.6%** | **64.1%** | **396** | **2,384** | **133** | **$0.025** |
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
  that the reader gave no `ok` answer. "Exact" counts a correct text with any status.
- **Confidently wrong:** the status is `ok`, but the answer is wrong. This is the worst result,
  because nobody checks it.
- **Needs a person:** the status is `review` or `retake`, or there is no answer.
- **p50, p95:** warm handler time (the Lambda `REPORT` line's `Duration`).
- **Cost:** AWS Lambda x86_64 prices of us-east-1 for the mean warm billed time, plus the request
  price. It leaves out the billed start-up time of a cold start and the price of API Gateway.
- **768 MB** is the size that the scoreboard judges: no size beats every baseline, so it shows the
  closest one. This pick looks at the test results, so the 768 MB row is the reader's best case.
  **1,769 MB** is the recommended size (see the README). **3,008 MB** is the size of the
  baselines in this table.
- The earlier reader and the reader are about equal on exact answers. At 768 MB the reader gets
  10 test photos right that the earlier reader gets wrong, and 9 the other way (McNemar p = 0.5).
- **By photo source** (test): the reader gets 73.5% to 75.5% of the web photos and 55.6% to 63.0% of
  the inspection photos exact. The earlier reader gets 72.5% and 66.7%. Inspection photos are the
  real use case.
- `SCOREBOARD.md` has every size that was measured for each baseline.

## Against the original baseline (RapidOCR with PP-OCRv4 models)

The first baseline was RapidOCR with PP-OCRv4 models in a container Lambda. It was measured once
on real AWS Lambda (x86_64, 110 photos for each size, one cold start), before this project. Those
numbers are the reference table in [`config/acceptance.json`](../config/acceptance.json); there
are no run files for them. The same reader was then measured in the stand-in, on the same photos
as this reader.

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

- The real AWS rows used other photos and other code to measure. Compare the size of the gap, not
  small differences. The stand-in rows used the same 516 photos and the same method for both.
- Peak memory: on real AWS it is Lambda's `Max Memory Used`; in the stand-in it is the process's
  own peak (`ru_maxrss`).

## Results by MemorySize

| MemorySize | vCPU share | Tier | p50 ms | p95 ms | Slowest ms | Cold start ms | Peak RSS MB | Exact (test) | Within 1 (test) | Exact (dev) | Cost per 1,000 |
| ---------- | ---------- | ---- | ------ | ------ | ---------- | ------------- | ----------- | ------------ | --------------- | ----------- | -------------- |
| 128 | 0.07 | lite, 29 s | 6,063 | 13,861 | 18,945 | 1,424 | 97 | 67.9% | 76.9% | 77.8% | $0.0150 |
| 192 | 0.11 | lite, 29 s | 4,265 | 12,561 | 17,469 | 1,020 | 98 | 67.3% | 76.3% | 78.9% | $0.0183 |
| 256 | 0.14 | lite | 2,203 | 3,741 | 5,668 | 1,392 | 122 | 68.6% | 78.2% | 76.9% | $0.0098 |
| 320 | 0.18 | lite | 1,733 | 2,981 | 6,411 | 1,341 | 127 | 68.6% | 78.2% | 77.2% | $0.0097 |
| 384 | 0.22 | lite | 1,437 | 2,670 | 5,451 | 987 | 126 | 68.6% | 78.2% | 77.2% | $0.0098 |
| 512 | 0.29 | lite + retry | 1,259 | 3,862 | 6,748 | 886 | 129 | 69.2% | 81.4% | 79.4% | $0.0146 |
| 640 | 0.36 | lite + retry | 968 | 3,947 | 5,299 | 748 | 129 | 69.9% | 78.8% | 79.7% | $0.0180 |
| 768 | 0.43 | lite + retry | 784 | 3,784 | 6,043 | 709 | 132 | 71.2% | 80.1% | 81.1% | $0.0195 |
| 1,024 | 0.58 | mid | 711 | 3,736 | 6,296 | 568 | 132 | 69.9% | 80.8% | 81.4% | $0.0243 |
| 1,536 | 0.87 | mid | 447 | 3,012 | 5,192 | 490 | 129 | 69.9% | 80.1% | 81.7% | $0.0273 |
| **1,769** | **1.00** | **full** | **396** | **2,384** | **3,606** | **512** | **133** | **69.9%** | **81.4%** | **81.7%** | **$0.0249** |
| 2,048 | 1.16 | full | 386 | 2,223 | 3,237 | 490 | 133 | 69.9% | 81.4% | 81.7% | $0.0273 |
| 3,008 | 1.70 | top, 2 workers | 342 | 1,825 | 3,481 | 470 | 165 | 69.9% | 81.4% | 81.7% | $0.0330 |
| 4,096 | 2.31 | top, 2 workers | 344 | 1,923 | 3,519 | 559 | 166 | 69.9% | 81.4% | 81.7% | $0.0471 |

- **Speed scales with the CPU share** up to 3,008 MB. 4,096 MB is not faster: it has the same
  2 workers.
- **Slowest photo:** from 1,769 MB up, every photo takes less than 5 s. From 256 to 1,536 MB,
  1 to 6 of the 516 photos take 5.2 to 6.7 s. At 128 and 192 MB the slowest photo takes 17 to 19 s.
- **Accuracy** rises a little with the size. Dev exact rises from 76.9% (256 MB) to 81.7% (from
  1,536 MB). With 156 test photos, one photo is 0.6 points, so the test steps between sizes are
  small. 128 and 192 MB read more than 256 MB, because their time limit (29 s) is larger.
- **Cost** is lowest at 256 to 384 MB ($0.010 per 1,000). 1,769 MB costs less than 1,536 and
  2,048 MB, because its full CPU makes each photo faster.
- **Dev exact** is from the same runs, on the 360 photos of the dev split. The reader was tuned on
  the dev split, so dev overstates test by about 12 points (81.7% against 69.9% at 1,769 MB).

## What is not met yet

The scoreboard's `--check` compares the reader (768 MB run) with each baseline run on each measure,
and checks fixed targets. Of 342 checks, 316 pass, 25 fail and 1 is deferred. In this public copy,
4 more checks fail by design, because the photos are not in the repository ("photo set complete",
and "every photo read" in the 3,008 MB target and in the two stretch targets that the scoreboard
judges on the 128 MB run). So the
public `SCOREBOARD.md` ends with `NOT MET: 29 of 342 checks failed`.

The 25 checks that fail:

- **Confidently wrong (7 checks):** the 768 MB run has 1 confidently wrong test answer (0.6%).
  Tesseract has none (4 runs). docTR at 1,536 MB, EasyOCR at 2,048 MB and the earlier reader at
  512 MB also have 0.6%, and a tie fails the check (3 runs).
- **Tesseract is faster (6 checks):** at 2,048 to 4,096 MB its p50 (358 to 405 ms) and p95 (1,391
  to 1,636 ms) are lower than those of the 768 MB run (784 and 3,784 ms). Tesseract reads only
  14.1% of the photos exactly.
- **Lower p95 (4 checks):** the HTTP service (2,982 ms), docTR at 3,008 MB (3,277 ms) and
  4,096 MB (2,559 ms) and the real AWS reference at 3,008 MB (3,500 ms) are below the 768 MB run's
  3,784 ms. These baselines run at 1.16 to 2.31 vCPU. The reader at 1,769 MB has 2,384 ms.
- **Cost (1 check):** Tesseract at 192 MB costs $0.018 per 1,000, the 768 MB run $0.020.
- **The targets at 3,008 MB (2 checks):** exact 69.9% is below the best baseline (70.5%), and
  1 confidently wrong answer is more than the best baseline's 0.
- **The stretch targets (5 checks):** no run at 256 MB or less has a slowest photo of at most 5 s
  (256 MB: 5.7 s, 4 of 516 photos over 5 s) or reaches 70.5% exact (256 MB: 68.6%, 128 MB:
  67.9%). The scoreboard then shows the 128 MB run (slowest photo 18.9 s, 67.9% exact) for the
  "256 MB or less" target, and the 128 MB target fails on exact too. Half of the best baseline for
  p95 and cost (696 ms and $0.009 per 1,000) is not reached at any size (best 1,825 ms and
  $0.0097).

The deferred check is "every label checked by 2 people": people have not verified the labels yet.

## Memory tiers

A Lambda gets CPU in proportion to its MemorySize: 1 vCPU at 1,769 MB. The reader reads
`AWS_LAMBDA_FUNCTION_MEMORY_SIZE` (Lambda sets it) and chooses its work from it.

| MemorySize | Tier | Work guard limit | Extra work | ONNX Runtime | Workers |
| ---------- | ---- | ---------------- | ---------- | ------------ | ------- |
| 128, 192 MB | lite | 29 s | none | minimal build, ORT-format models | 1 |
| 256-511 MB | lite | 5 s | none | release build | 1 |
| 512-1,023 MB | lite | 5 s | retry of weak or known-wrong answers at 1,280 px (960 px when only that fits) | release | 1 |
| 1,024-1,768 MB | mid | 5 s | larger step limits, retry at 1,280 px | release | 1 |
| 1,769-2,653 MB | full | 5 s | no step limits, retry at 1,280 px, zoom on weak answers | release | 1 |
| 2,654 MB and more | top | 5 s | as full | release | 2; 3 from 4,423 MB; 4 from 6,192 MB |

- **Work guard:** the reader counts the work of each step (detector pixels, recogniser columns).
  It skips an optional step if the total does not fit the limit at this MemorySize. The limit is
  an estimate, not a hard limit (see the slowest photos above). The time left of the Lambda call
  (`Lambda-Runtime-Deadline-Ms`) also limits it. The count does not depend on the machine's speed,
  so the same photo gets the same work and, with the same build and CPU type, the same answer.
- **Workers** follow the CPU share: `floor(MemorySize / 1769 + 0.5)`, at most 4 and at most the
  visible cores. The answer does not depend on the number of workers.
- **Memory:** the image uses jemalloc, and the ONNX Runtime memory arena is off. A photo is decoded
  only when its decode fits a budget of 3/4 of (MemorySize - 96 MB), at least 16 MB. A larger JPEG
  is decoded at 1/2, 1/4 or 1/8 of its size. Any other larger photo answers `retake` ("photo too
  large to decode in this memory size").
- Measured sizes: 128 to 4,096 MB. The reader runs at larger sizes too, but they were not measured.

## How the numbers are made

- **Stand-in:** [fakecloud](https://github.com/faiscadev/fakecloud) 0.52.0 runs each container
  Lambda in Docker. A wrapper (`tools/fakecloud_cpu_docker.sh`) gives each function container
  `MemorySize / 1769` CPUs, `ceil(MemorySize / 1769)` cores and a memory limit of exactly
  MemorySize. All timed runs (the reader and the baselines) ran on the same 8-vCPU Intel Xeon cloud
  machine. Up to 4 runs ran at once, each on its own cores. Details: [BENCHMARK.md](BENCHMARK.md).
- **Photos:** each photo is sent as an upload page sends it: upright, long side at most 1,600 px,
  JPEG. Every photo once warm, plus 10 cold starts for each size.
- **Accuracy** is scored on the frozen test split (156 photos: 54 inspection, 102 web). The reader
  was tuned on the dev split only.
- **Not real AWS.** Real Lambda CPUs can be faster or slower. The stand-in gives every system the
  same conditions, so the comparison holds. The times are not a promise of real Lambda times.
- **The checks:** an accuracy check passes on any gain in exact answers (the McNemar p value is
  shown, not used). The p50 and p95 checks need a 95% interval of the difference fully below zero.
  Cold start, memory and cost are compared as single numbers. The 342 checks have no correction
  for many comparisons.

## Data and labels

- **516 photos:** 177 inspection photos and 339 web photos. The frozen split has 360 dev photos and
  156 test photos.
- **Inspection photos are customer data.** They are not in this repository, and no text read from
  them is in it (see [VERIFY.md](VERIFY.md)).
- **Web photos** are openly licensed (Wikimedia Commons, Roboflow Universe). They are not in this
  repository either. Their source, licence and author are in
  [`data/web_photo_credits.csv`](../data/web_photo_credits.csv). Their labels are in
  [`measurements/labels/truth.csv`](../measurements/labels/truth.csv).
- **Labels:** multimodal models drafted each label blind, from an anonymised copy of the photo. Two
  further models checked the hard cases and every test label. People have not verified the labels
  yet, so treat the accuracy numbers as close, not exact.

Design decisions and the measured effect of each change: [RESULTS.md](RESULTS.md).
