#!/usr/bin/env python3
"""Run a reader over the augmented set (tools/make_augmented.py), one JSONL file per transform.

  python tools/run_augmented.py --out /root/aug/runs/full --memory 3008          # candidate, full tier
  python tools/run_augmented.py --out /root/aug/runs/lite --memory 256           # candidate, small sizes
  python tools/run_augmented.py --engine pc-reader --out /root/aug/runs/pc --test-sample 50
  python tools/run_augmented.py --photos /root/aug/sizes/640 --out /root/aug/runs/size_640.jsonl

Candidate: the Rust CLI (`vinread --batch`, $BIN, models in $VIN_MODELS, ONNX Runtime in
$ORT_DYLIB_PATH), N processes with one ONNX Runtime thread each; AWS_LAMBDA_FUNCTION_MEMORY_SIZE
(--memory) picks the engine's work-limit tier as in the Lambda. The earlier reader:
prior/pc-reader/ocr_vin.py (read_identifier, RapidOCR with one thread per process), N processes.
A transform whose JSONL exists is skipped (the run can be resumed). With --photos, every photo of
that folder is read into one JSONL file. Each line: the reader's answer plus `file` and `cpu_ms`.
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUG = ROOT / 'data/vin/augmented'


def run_vinread(files, out, n):
    tmp = Path(tempfile.mkdtemp())
    parts, procs = [], []
    env = dict(os.environ, VIN_THREADS='1')
    for i in range(n):
        chunk = files[i::n]
        if not chunk:
            continue
        p = tmp / f'part{i}.jsonl'
        parts.append(p)
        procs.append(subprocess.Popen([os.environ['BIN'], '--batch', *map(str, chunk)], stdout=open(p, 'w'),
                                      stderr=subprocess.DEVNULL, env=env))
    bad = [(i, pr.wait()) for i, pr in enumerate(procs)]
    bad = [(i, rc) for i, rc in bad if rc]
    if bad:  # a crashed process leaves photos without an answer: do not mark the transform done
        raise SystemExit(f'vinread failed (part, exit code): {bad}; parts kept in {tmp}')
    with open(out, 'w') as fh:
        for p in parts:
            fh.write(p.read_text())
            p.unlink()
    tmp.rmdir()


_ENGINE = None


def _pc_init():
    global _ENGINE
    sys.path.insert(0, str(ROOT / 'prior/pc-reader'))
    from rapidocr import RapidOCR
    _ENGINE = RapidOCR(params={'EngineConfig.onnxruntime.intra_op_num_threads': 1,
                               'EngineConfig.onnxruntime.inter_op_num_threads': 1})


def _pc_read(path):
    import ocr_vin
    t = time.process_time()
    try:
        r = ocr_vin.read_identifier(_ENGINE, Path(path))
    except Exception as e:  # noqa: BLE001  (a failure is an answer: retake)
        r = {'vin': '', 'status': 'error', 'reason': f'exception: {e}'}
    cpu = (time.process_time() - t) * 1000
    keep = {k: r.get(k) for k in ('vin', 'kind', 'confidence', 'checksum_ok', 'orientation', 'status', 'reason', 'method')}
    keep['text'] = r.get('vin') or ''
    keep['candidates'] = r.get('candidates') or []
    keep['file'] = Path(path).name
    keep['cpu_ms'] = round(cpu, 1)
    return json.dumps(keep, default=str)


def run_pc(files, out, n):
    import multiprocessing as mp
    with mp.get_context('fork').Pool(n, _pc_init) as pool, open(out, 'w') as fh:
        for line in pool.imap_unordered(_pc_read, [str(f) for f in files], chunksize=2):
            fh.write(line + '\n')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--engine', choices=['vinread', 'pc-reader'], default='vinread')
    ap.add_argument('--out', required=True, help='folder of <transform>.jsonl (or a .jsonl file with --photos)')
    ap.add_argument('--memory', type=int, help='AWS_LAMBDA_FUNCTION_MEMORY_SIZE for the candidate')
    ap.add_argument('-n', type=int, default=4, help='processes')
    ap.add_argument('--aug', default=str(AUG))
    ap.add_argument('--test-sample', type=int, default=0, help='only this many test source photos (seeded, by source set); no dev')
    ap.add_argument('--photos', help='read every photo of this folder into --out (one JSONL)')
    a = ap.parse_args()
    if a.memory:
        os.environ['AWS_LAMBDA_FUNCTION_MEMORY_SIZE'] = str(a.memory)
    run = run_vinread if a.engine == 'vinread' else run_pc

    if a.photos:
        files = sorted(Path(a.photos).iterdir())
        t0 = time.time()
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        run(files, a.out, a.n)
        print(f'{len(files)} photos -> {a.out} ({time.time() - t0:.0f} s)', flush=True)
        return

    aug = Path(a.aug)
    rows = list(csv.DictReader(open(aug / 'augmented.csv', encoding='utf-8')))
    if a.test_sample:
        import numpy as np
        rng = np.random.default_rng(13)
        keep = set()
        srcs = sorted({(r['source_set'], r['source_file']) for r in rows if r['split'] == 'test'})
        for s in ('inspection', 'web'):
            pool = [f for ss, f in srcs if ss == s]
            k = round(a.test_sample * len(pool) / len(srcs))
            keep |= {pool[i] for i in rng.choice(len(pool), min(k, len(pool)), replace=False)}
        rows = [r for r in rows if r['source_file'] in keep]
        print(f'test sample: {len(keep)} source photos', flush=True)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for t in dict.fromkeys(r['transform'] for r in rows):
        dest = out / f'{t}.jsonl'
        if dest.exists():
            continue
        files = [aug / r['augmented_file'] for r in rows if r['transform'] == t]
        t0 = time.time()
        run(files, str(dest) + '.part', a.n)
        os.replace(str(dest) + '.part', dest)
        print(f'{t}: {len(files)} images, {time.time() - t0:.0f} s', flush=True)


if __name__ == '__main__':
    main()
