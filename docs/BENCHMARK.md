# Benchmark: Lambda stand-in, runs and scoreboard

This page tells how the numbers in the README and in [SCORES.md](SCORES.md) are made. All timed runs use the same method for
the reader and for every baseline.

## 1. The Lambda stand-in (fakecloud)

The timed runs do not use real AWS. They use [fakecloud](https://github.com/faiscadev/fakecloud),
a local AWS emulator that runs container Lambdas in Docker. fakecloud sets no CPU limit, so
`tools/fakecloud_cpu_docker.sh` wraps the Docker CLI. The wrapper gives each function container
the CPU share of a real Lambda from its start:

- `--cpus MemorySize / 1769`
- `--cpuset-cpus 0 .. ceil(MemorySize / 1769) - 1`

With `STANDIN_EXACT_MEMORY=1` the memory limit is exactly MemorySize (no swap). Then a function
that uses too much memory stops, as on Lambda.

Start fakecloud with the wrapper (from the repository root):

```bash
mkdir -p "$PWD/standin-log"
docker run -d --name fakecloud --restart unless-stopped -p 127.0.0.1:4566:4566 \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$PWD/tools/fakecloud_cpu_docker.sh:/opt/fakecloud_cpu_docker.sh:ro" \
  -v "$PWD/standin-log:/log" \
  -e FAKECLOUD_CONTAINER_CLI=/opt/fakecloud_cpu_docker.sh -e FAKECLOUD_CPU_LOG=/log/cpu.log \
  --add-host host.docker.internal:host-gateway ghcr.io/faiscadev/fakecloud:0.52.0
```

All runs in this repository used fakecloud 0.52.0. After you change the wrapper, run
`docker restart fakecloud`.

## 2. Measure one image

`tools/standin_bench.py` measures any Lambda image whose handler takes the event of
`lambda/handler.py` (`--event bench`) or of the earlier reader (`--event pc-reader`). It needs a
Python with `boto3`, `numpy`, `opencv-python-headless`, `pillow` and `pillow-heif`:

```bash
uv venv --python 3.12 .venv-standin     # numpy 2.3 needs Python 3.11 or later
uv pip install -p .venv-standin/bin/python boto3 numpy==2.3.5 opencv-python-headless==4.10.0.84 pillow==13.0.0 pillow-heif==1.9.0
.venv-standin/bin/python tools/standin_bench.py <photo folder> --image vin-ocr-lambda --engine vinread \
  --memory 1769 --exact-memory --run-id my-run-1769 --role candidate --runs-dir /tmp/my-runs
```

The photo folder must hold the subfolders `inspection/` and `web/` (or give `--photos` with a list
of paths). The tool does these steps:

1. It checks that the image works with no network (`--network none`), so the models are in the image.
2. It pushes the image to fakecloud's container registry and makes the function.
3. It sends each photo as an upload page does: upright, long side at most 1,600 px, JPEG quality 0.88.
4. It makes one warm-up call, then calls every photo once (warm), then starts `--cold` new
   environments (default 10) for the cold starts.
5. It writes a run to `measurements/runs/<run id>/` (format below).

`tools/standin_bench.py --help` lists every option. `--rie` uses a plain container with the AWS
Runtime Interface Emulator instead of fakecloud. `--find-min` finds the smallest MemorySize that
works.

The runs in this repository ran up to 4 sizes side by side on one 8-vCPU machine. Each run had
its own physical cores (`--cpuset <first core>`), and the cold starts and the offline check ran
on the same cores. A test with 4 runs at once gave the same warm times as one run alone, within
the machine's own spread.

## 3. Runs

A run is a folder `measurements/runs/<run id>/` with two files. `tools/runlib.py` documents the
format.

- `run.json`: what ran, the role (`baseline`, `candidate` or `historical`), the platform, the
  MemorySize, the CPU limit, the visible cores, the image size, the settings and the machine (a
  hash, not a name).
- `results.jsonl`: one line for each call: the answer, the status, the handler time, the billed
  time, the cold start time and the peak memory.

A finished run is never changed. A new measurement gets a new run id.

**Redaction.** The inspection photos are customer data. In the public runs, each inspection photo
has an opaque id (`inspection/insp_<hash>.jpg`). Every text read from an inspection photo is
removed. The answer fields hold stand-in values: they give the same result (exact, within one
edit, wrong or no answer) against the stand-in labels in `measurements/labels/truth.csv`. The web
photos keep their names, labels and texts.

## 4. Scoreboard

```bash
python3 tools/scoreboard.py                                             # table of every run
python3 tools/scoreboard.py --auto --check --report /tmp/SCOREBOARD.md  # choose runs by role, check every target
```

The scoreboard uses only the Python standard library. It reads the labels and the frozen split
that `config/acceptance.json` names (`measurements/labels/`).

**Accuracy is scored on the frozen test split only** (156 photos). The dev split (360 photos) is
for tuning. Each photo is in one split only. Photos of the same source (for example two photos of
one plate) are in the same split.

| Per-photo result | Meaning |
|---|---|
| exact | The answer (capitals and digits only) is the same as the label. For a photo with no identifier or an unreadable one: the reader gives no confident answer. |
| within one edit | The answer is at most one character different from the label. A person can correct it. |
| confidently wrong | The status is `ok`, but the answer is not exact. This is the worst result. |
| retake | The status is `review` or `retake`, or there is no answer. |

| Metric | Definition |
|---|---|
| p50, p95, max | Warm calls only, from the Lambda REPORT `Duration`. Nearest-rank percentiles. |
| init | Median `Init Duration` of the cold starts |
| peak memory | The highest peak RSS of the handler |
| cost per 1,000 photos | 1,000 x (MemorySize / 1,024 x mean billed seconds x price per GB-s + price per request), with the prices in `config/acceptance.json` |

`--check` applies the targets in `config/acceptance.json`:

- **REQUIRED:** at 3,008 MB, the slowest warm photo takes at most 5 s, no errors, the same answer
  on each repeat, the models are in the image, and the accuracy is at least that of the best
  baseline.
- **BEAT-ALL:** at its judged MemorySize, the reader beats every baseline run on the test photos
  that both read: higher exact rate, lower confidently-wrong rate, lower p50 and p95 (a paired
  bootstrap interval of the difference must be below zero), lower cold start, peak memory, image
  size and cost.
- **STRETCH:** at 256 MB the slowest warm photo takes at most 5 s. At 128 MB it takes at most
  29 s and the cold start at most 10 s.

In the public tree 4 checks fail by design, because the photos are not in the repository: the
SETUP check "photo set complete" (it counts the image files in `data/vin/`) and the "every photo
read" parts of the REQUIRED check at 3,008 MB and of the two STRETCH checks that the scoreboard
judges on the 128 MB run. `config/acceptance.json`
has every gate term (also the peak memory limit, the package size and the confidently wrong
limit); this list gives the main ones.

## 5. Labels

Each photo has one label: the identifier text, its kind (`vin`, `hin`, `serial` or `other`) and a
confidence. Multimodal models drafted every label blind (the model saw only an anonymised copy
of the photo). Two further models checked the hard cases and all test labels. People will verify
every label later. Until then, the scoreboard shows the two-person check as DEFERRED.
