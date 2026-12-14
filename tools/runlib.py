"""The run format: how every measurement in this repo is stored, so tools/scoreboard.py can
compare any two pipelines on the same photos.

A run is a folder measurements/runs/<run_id>/ with two files:

run.json (one object):
  run_id        str   folder name
  role          str   "baseline" | "candidate" | "historical" (other hardware or a scratch/test run:
                      shown in the table, never used by --auto)
  pipeline      str   what ran, e.g. "rapidocr-3.10.1 PP-OCRv4 det960" or "http-service (apigw)"
  engine        str   rapid | paddle | doctr | easyocr | tesseract | bench | <new name>
  platform      str   "bench-api" (the real AWS bench) | "bench-mock" (tools/mock_bench_api.py)
                      | "standin-fakecloud" | "standin-aws-emulator"
                      | "standin-rie" (plain container + Lambda Runtime Interface Emulator)
                      | "browser" | "local-process" | "user-pc"
  memory_mb     int|null   Lambda MemorySize (null when not a Lambda)
  arch          str|null   x86_64 | arm64
  cpus          float|null CPU time limit given to the function (docker --cpus); a Lambda stand-in
                           must use memory_mb / 1769
  visible_cpus  int|null   cores the function can see (docker --cpuset-cpus); a Lambda stand-in must
                           use ceil(memory_mb / 1769)
  offline       bool|null  true when the function ran with no network (docker --network none), which
                           proves the models are baked in (the specification's constraint 3)
  package_mb    float|null deployment size: unzipped zip package, or container image size
  settings      object     rotate, mode, max_side, min_score, kind, gate, upload_size, det_side, ...
  photo_set     object     {"dir": "...", "count": n, "list_sha256": "..."}
  host          object     from host_info() (no host names: a short hash identifies the machine)
  started_at / finished_at  ISO-8601 UTC
  notes         str

results.jsonl (one JSON object per invocation; a photo may appear several times when timings repeat):
  photo         str   path relative to the photo root data/vin (forward slashes), e.g.
                      "inspection/insp_0123456789ab.jpg" or
                      "web/vin_plate_001.jpg"; the scoreboard matches photos by file name
  repeat        int   0 for the first call of this photo
  best_vin      str|null   the VIN the pipeline settled on (website rule: first check-digit-valid
                           candidate, else the first candidate)
  vin_check_ok  bool|null
  vins          list  [{"vin": "...", "check_digit_ok": bool}]
  texts         list  [[text, score], ...]  everything read
  status        str   ok | review | retake | error
  error         str|null
  handler_ms    float|null  time inside the function (Lambda REPORT "Duration", or the bench's own timing)
  billed_ms     float|null  Lambda "Billed Duration" when known
  total_ms      float|null  end to end as the caller saw it
  cold          bool        this call included the function's init (cold start)
  init_ms       float|null  Lambda "Init Duration" (cold calls only)
  max_rss_mb    float|null  peak memory of the function: REPORT "Max Memory Used" on real Lambda; in
                            the stand-ins (whose REPORT lacks it or fakes it) the handler's lambda.maxrss_mb
  memory_mb     int|null    Lambda MemorySize reported for this call
  The output contract (phase 4 of the specification and constraint 5 of the specification; `kind`
  as in the earlier reader, prior/pc-reader), copied
  from the function's response; required in candidate runs (the scoreboard's "contract" check):
  text          str   the identifier the function answers with ("" when none); scored when present
  vin           str|null
  kind          str   vin | hin | serial | other ("" when no answer): the label kinds of the ground truth
  confidence    float|str
  candidates    list
  checksum_ok   bool|null
  orientation   int|str
  reason        str
"""
import datetime
import hashlib
import json
import os
import platform
import socket
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / 'measurements' / 'runs'
PHOTO_ROOT = ROOT / 'data' / 'vin'          # results' photo paths are relative to this
CANONICAL = ('inspection', 'web')            # the specification's photo set: data/vin/inspection + data/vin/web
IMAGE_EXT = {'.jpg', '.jpeg', '.png', '.bmp', '.webp', '.tif', '.tiff', '.heic', '.heif'}
CONTRACT = ('text', 'vin', 'kind', 'confidence', 'candidates', 'checksum_ok', 'orientation', 'status', 'reason')


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')


def host_info():
    """What machine a measurement ran on. Never includes secrets or host names (host_id is a hash)."""
    info = {'host_id': hashlib.sha256(socket.gethostname().encode()).hexdigest()[:10], 'system': platform.platform(), 'machine': platform.machine(),
            'python': platform.python_version(), 'cpu_count': os.cpu_count()}
    try:
        if Path('/proc/cpuinfo').exists():
            for line in Path('/proc/cpuinfo').read_text().splitlines():
                if line.startswith('model name'):
                    info['cpu'] = line.split(':', 1)[1].strip()
                    break
            mem = Path('/proc/meminfo').read_text().split('\n')[0].split()
            info['mem_gb'] = round(int(mem[1]) / 1024 / 1024, 1)
        else:
            info['cpu'] = platform.processor()
    except Exception:
        pass
    try:
        gpu = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.total', '--format=csv,noheader'],
                             capture_output=True, text=True, timeout=10)
        if gpu.returncode == 0 and gpu.stdout.strip():
            info['gpu'] = gpu.stdout.strip().splitlines()
    except Exception:
        pass
    return info


def canonical_photos(root=PHOTO_ROOT):
    """The specification's photo set: every image in data/vin/inspection and data/vin/web, as paths relative
    to data/vin (augmented/ and other folders are not part of it)."""
    out = []
    for sub in CANONICAL:
        d = Path(root) / sub
        if d.is_dir():
            out += [p.relative_to(root).as_posix() for p in sorted(d.rglob('*'))
                    if p.is_file() and p.suffix.lower() in IMAGE_EXT]
    return out


def photo_set(photos, photo_dir):
    names = sorted(name for _, name in photos)
    return {'dir': str(photo_dir), 'count': len(names),
            'list_sha256': hashlib.sha256('\n'.join(names).encode()).hexdigest()}


class RunWriter:
    """Writes run.json at the start and end, and results.jsonl as rows arrive (safe to interrupt)."""

    def __init__(self, run_id, meta, runs_dir=RUNS, overwrite=False):
        self.dir = Path(runs_dir) / run_id
        if self.dir.exists() and any(self.dir.iterdir()) and not overwrite:
            raise SystemExit(f'{self.dir} already exists; pick another --run-id or pass --overwrite')
        self.dir.mkdir(parents=True, exist_ok=True)
        self.meta = {'run_id': run_id, 'started_at': now(), 'host': host_info(), **meta}
        self._write_meta()
        self.f = open(self.dir / 'results.jsonl', 'w', encoding='utf-8')
        self.n = 0

    def _write_meta(self):
        (self.dir / 'run.json').write_text(json.dumps(self.meta, indent=1, default=str), encoding='utf-8')

    def add(self, row):
        self.f.write(json.dumps(row, default=str) + '\n')
        self.f.flush()
        self.n += 1

    def close(self, **extra):
        self.f.close()
        self.meta.update(extra, finished_at=now(), rows=self.n)
        self._write_meta()
        return self.dir


def load_run(run_dir):
    run_dir = Path(run_dir)
    meta = json.loads((run_dir / 'run.json').read_text(encoding='utf-8'))
    rows = []
    rf = run_dir / 'results.jsonl'
    if rf.exists():
        rows = [json.loads(line) for line in rf.read_text(encoding='utf-8').splitlines() if line.strip()]
    return meta, rows


def all_runs(runs_dir=RUNS):
    out = {}
    for d in sorted(Path(runs_dir).glob('*/run.json')):
        meta, rows = load_run(d.parent)
        out[meta['run_id']] = (meta, rows)
    return out
