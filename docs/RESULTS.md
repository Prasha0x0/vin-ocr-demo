# Design notes and measured effects

This page lists the main design decisions and the measurement behind each. The dev rows come from
the dev split (360 photos with a group, 363 with the wide-shot copies' sources). The test split
was not used for any design decision. (Only the scoreboard's summary looks at it, when it picks
the size that is closest to beating every baseline; see [SCORES.md](SCORES.md).) The dev runs
behind these tables are not in this repository: this page is their record. (The dev exact column
of SCORES.md comes from the published stand-in runs, so it can differ a little from these rows.) "Half A / B" are the two halves of the dev split (by source group).
A change was kept only when both halves improved or held.

Rows of one table are comparable. Rows of different tables come from different machines.

## 1. Runtime: compiled, not Python

Containers with the memory cap and the CPU share of Lambda, PP-OCRv6 tiny detector:

| | Python + numpy + onnxruntime + Pillow | Compiled (C++ first, then Rust) |
|---|---|---|
| 128 MB | out of memory in every variant | works: init 1.2 s, peak 129 MB (an early build; the final image peaks at 97 MB) |
| 256 MB: init / peak RSS | 2.8 s / 173 MB | 0.5 s / 127 MB |

- The ONNX Runtime memory arena adds about 56 MB. OpenCV adds about 14 MB. Both stay out.
- Python cannot reach 128 MB, so the Lambda reader is a compiled binary. The Rust port gives the
  same answers as the C++ version on 354 of 363 dev photos (the JPEG decoders differ in the last
  bit).
- **Two ONNX Runtime libraries in the image.** The release library (35 MB) is about 30% faster.
  A minimal build with only the models' operators (8 MB, ORT-format models) needs about 25 MB less
  at init and 33 to 45 MB less at the peak (two measurements). The image uses the minimal one below 256 MB only.
- **jemalloc.** glibc 2.34 (Amazon Linux 2023) keeps the freed buffers of ONNX Runtime's runs, and
  the peak grows over a warm container's photos: 160 MB on 40 dev photos. With jemalloc the peak
  is 125 MB, at the same CPU time.

## 2. Accuracy steps (dev split)

| Step | Dev exact | Confidently wrong |
|---|---|---|
| Detector tiny + recogniser small (cut to 71 classes) | 69.4% | 3.3% |
| + HIN inside longer words, VIN windows | 70.5% | 3.3% |
| + serial, HIN and chassis answers are `review` (no check exists) | 70.5% | 0.3% |
| + strips cut 0.3 x height longer at each end, second pass with the small detector on a CLAHE copy | 74.1% | 0.0% |
| + more label words, serial prefixes, VIN windows up to 24 characters, short serials, maker-code repair | 76.6% | 0.0% |
| + second-pass detector at 640 px, a VIN without a label is `ok` only when its text is at least 20 px high | 76.9% | 0.0% |
| + orientation probe (text that runs up or down is turned first) | 78.2% | 0.0% |
| + retry of weak answers at 1,280 px and zoom on the best line (full tier) | 80.7% | 0.0% |
| + recogniser batches of at most 1,024 strip columns | 81.0% | 0.0% |
| + retry also for a VIN known to be wrong (kept only as a VIN proven by its check digit), retry at 1,280 px from 512 MB (final engine 7cfa5350; 1,769 MB) | 81.5% | 0.0% |

The earlier reader (Python, the strongest baseline) reads 73.6% of the same dev photos exactly,
with 3.0% confidently wrong.

What did not help on both halves (not kept): a second recogniser vote (PP-OCRv4), a larger first
detector (960 px), int8 detectors (not faster on AVX2 CPUs without VNNI), a fine-tuned detector
(more confidently wrong answers), a recogniser trained here (slower, not more accurate), bicubic
strips for small text, joined neighbour lines.

**Orientation.** On 400 turned and tilted copies of 40 dev photos, copies turned 180 degrees went
from 4 to 28 of 40 exact, 90 degrees from 25 to 27, 270 degrees from 25 to 29. The upright and
tilted copies did not lose.

**Wide shots.** Copies of each dev photo at half size in a frame of the full size (small text in a
large photo): 50.1% exact before the retry and zoom, 57.0% after (inspection photos 48.0% to 62.6%).

## 3. Speed and memory

**Cascade.** The tiny recogniser reads every line. The small recogniser reads again only lines with
6 or more letters and digits. Same accuracy, about 25% less CPU.

**Detector bands.** The detector runs on bands of 256 rows with 64 rows of context, and a
recogniser batch holds at most 2,048 strip columns (now 1,024). Together they lowered the peak
memory from 211 to 108 MB, with no loss of accuracy.

**Threads and workers.** Two ONNX Runtime threads in one session cost 50% more CPU (spinning) for
the same wall time. Under Lambda's CPU quota that is slower. Workers (one session with one thread
each, taking detector bands and recogniser batches from a shared counter) keep the CPU time and
lower the wall time:

| Setting (one process, all dev photos) | Wall ms mean / p95 | CPU ms mean | Peak RSS MB |
|---|---|---|---|
| 1 worker, 1 vCPU | 935 / 1,950 | 937 | 143 |
| 1 worker, 2 ONNX Runtime threads | 721 / 1,410 | 1,444 | 139 |
| 2 workers, 2 physical cores | 673 / 1,421 | 964 | 214 |
| 3 workers, 3 physical cores | 574 / 1,198 | 968 | 285 |

So the number of workers follows the CPU share (`floor(MemorySize / 1769 + 0.5)`), not the
visible cores. In the top tier, only the first detector gets a session per worker (the detector
uses 60% of the CPU). On 40 dev photos this tier peaked at about 162 MB and was 14% to 16% faster
than one worker.

**The CPU quota itself costs CPU.** The same binary on 10 hard photos used 4.5 CPU-s with 1 full
CPU and 6.1 to 6.4 CPU-s with 0.145 CPU (the share of 256 MB). With a small quota, the process is
off the CPU for most of each 100 ms period, and the detector's working set is cold again when it
returns. This is why 256 MB is the hardest size: the slowest photo must take at most 5 s.

**Work guard.** A least-squares fit of the stand-in CPU times at 256 MB on the work counts of
each photo: 2.73e-4 ms per pixel of the first detector's input, 7.35 times that per pixel of the
small detector, 296 times per column of the small recogniser, 64 times per column of the tiny
recogniser (residual sd 78 ms). The guard costs 4 to 6 dev photos at 256 MB and keeps the
predicted slowest photo at 4.4 s. Its budget grows with the MemorySize, so the accuracy rises from
256 to 768 MB.

## 4. Image size of the upload

On 12,214 augmented copies (blur, noise, glare, perspective, turns, JPEG quality, scale), the
accuracy holds down to an upload of 1,600 px on the long side and falls below it. The stand-in and
the demo send photos at 1,600 px.
