"""Measure an OCR Lambda container image in the local stand-in and write a run (tools/runlib.py).

Procedure and facts: docs/BENCHMARK.md. Run it on the timing host (Docker), with a Python that has boto3,
numpy, OpenCV, Pillow and pillow-heif (some photos are HEIC files named .jpeg; the timing host:
/opt/bench/venvs/standin/bin/python), from the repo root.

Modes
  fakecloud (default, platform standin-fakecloud): fakecloud must run with
      FAKECLOUD_CONTAINER_CLI=tools/fakecloud_cpu_docker.sh (docs/BENCHMARK.md step 2). The tool
      pushes the image to fakecloud's ECR, creates the function (PackageType Image, x86_64,
      MemorySize, Timeout), checks the function container's CPU and memory limits with docker
      inspect, and calls it with Invoke(LogType=Tail): Duration, Billed Duration and Init Duration
      come from the REPORT line.
  --rie (platform standin-rie): a plain container of the image with the Lambda limits
      (--memory = --memory-swap = MemorySize, --cpus MemorySize/1769, ceil(MemorySize/1769) cores),
      called through the Runtime Interface Emulator of the AWS base image. Init comes from its
      INIT REPORT line, the peak from the container's cgroup (memory.peak). Running out of memory
      kills the runtime as on Lambda.
  --find-min (RIE): the smallest MemorySize (from config/acceptance.json memory_sizes_to_try_mb)
      at which the image starts and answers every probe photo; writes a JSON file, no run.
  --offline-check: one call of the handler with no network and a read-only file system except
      /tmp; prints the answer. A run records "offline": true only when this passed (it runs
      first unless --skip-offline-check).

Every photo is sent as the bench page sends it (ocr_bench_csv.upload_bytes: upright, long side
<= 1600 px, JPEG 0.88). Per execution environment: one discarded warm-up call, then every photo
--repeats times (warm), then --cold new environments (one call each; fakecloud: a changed
environment variable makes fakecloud start a new container; RIE: a new container).

Events: --event bench (lambda/handler.py: {"body_b64", "params"}; the answer has the bench fields,
the output contract fields and lambda.maxrss_mb) or --event pc-reader (prior/pc-reader/lambda:
{"image_b64"}; the answer has the contract fields and peak_ram_mb). Any image whose handler follows
one of these works.

Resuming: --resume continues a run folder that has no finished_at: it calls only the (photo, repeat)
pairs and cold samples still missing, including photos added to the set since. --hold-open
leaves the run unfinished (no finished_at) so more photos can join it later; a run that has
finished_at is never changed.

Examples (the timing host, repo root):
  P=/opt/bench/venvs/standin/bin/python
  $P tools/standin_bench.py --image vin-ocr:rapid --engine rapid --memory 3008 --limit 10 \
      --run-id smoke-rapid-3008 --role historical
  $P tools/standin_bench.py --image vin-ocr:pc-reader --engine pc-reader --event pc-reader \
      --memory 3008 --run-id standin-fc-pc-reader-3008 --role baseline
  $P tools/standin_bench.py --image vin-ocr:rapid --find-min --out min-rapid.json
"""
import argparse
import base64
import hashlib
import json
import math
import os
import re
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import runlib  # noqa: E402
import ocr_bench_csv as bench  # noqa: E402

MB_PER_VCPU = 1769
ACCOUNT = '000000000000'
REGION = 'us-east-1'
ROLE = f'arn:aws:iam::{ACCOUNT}:role/lambda-standin'
REPORT_RE = {k: re.compile(p) for k, p in {
    'duration': r'(?<!Init )(?<!Billed )\bDuration: ([\d.]+) ms', 'billed': r'Billed Duration: ([\d.]+) ms',
    'init': r'Init Duration: ([\d.]+) ms', 'memory': r'Memory Size: (\d+) MB',
    'max_used': r'Max Memory Used: (\d+) MB'}.items()}
INIT_REPORT_RE = re.compile(r'INIT REPORT.*?(?:durationMs|Duration)["=:]* ?([\d.]+)', re.I)
CONTRACT = runlib.CONTRACT


def sh(*cmd, check=True, timeout=None):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode:
        raise RuntimeError(f'{" ".join(cmd[:4])}...: {r.stderr.strip()[-500:]}')
    return r.stdout.strip()


def cpu_limits(memory_mb, cpuset=None):
    cpus = round(memory_mb / MB_PER_VCPU, 3)
    visible = math.ceil(memory_mb / MB_PER_VCPU)
    if cpuset:
        first = int(cpuset.split('-')[0].split(',')[0])
        cpuset = f'{first}-{first + visible - 1}' if visible > 1 else str(first)
    else:
        cpuset = f'0-{visible - 1}' if visible > 1 else '0'
    return cpus, visible, cpuset


def cpuset_count(s):
    n = 0
    for part in s.split(','):
        a, _, b = part.partition('-')
        n += (int(b) - int(a) + 1) if b else 1
    return n


def image_mb(image):
    return round(int(sh('docker', 'image', 'inspect', '-f', '{{.Size}}', image)) / 2 ** 20, 1)


# ---------------------------------------------------------------- photos and events
def photo_list(root, args):
    if args.photos:
        names = [ln.strip() for ln in Path(args.photos).read_text().splitlines() if ln.strip() and not ln.startswith('#')]
    else:
        names = runlib.canonical_photos(root)
    if args.limit:
        step = max(1, len(names) // args.limit) if args.spread else 1
        names = names[::step][:args.limit]
    return names


def make_event(raw, kind, params):
    sent = bench.upload_bytes(raw, 1600)
    b64 = base64.b64encode(sent).decode()
    if kind == 'pc-reader':
        return {'image_b64': b64}, len(sent)
    return {'body_b64': b64, 'params': params or {}}, len(sent)


def row_from_answer(ans, kind):
    """The run row's answer fields from the function's JSON answer (see runlib's results.jsonl)."""
    row = {}
    if not isinstance(ans, dict) or ('status' not in ans and 'text' not in ans):
        msg = ans.get('errorMessage') or ans.get('message') if isinstance(ans, dict) else None
        return {'status': 'error', 'error': (msg or json.dumps(ans)[:300])}
    if kind == 'pc-reader':
        cands = [c for c in (ans.get('candidates') or []) if isinstance(c, str)]
        # only well-formed VINs: check_digit_ok raises on a character a VIN never uses (I, O, Q, ...)
        vins = [{'vin': c, 'check_digit_ok': bench.check_digit_ok(c)} for c in cands if bench.VIN_CHARS.fullmatch(c)]
        row.update(texts=[], vins=vins, max_rss_mb=ans.get('peak_ram_mb'), function_s=ans.get('seconds'))
        best = ans.get('vin') if ans.get('kind') == 'vin' else None
        row.update(best_vin=best or None, vin_check_ok=ans.get('checksum_ok') if best else None)
    else:
        vins = ans.get('vins') or []
        best = bench.best_vin(vins)
        lam = ans.get('lambda') or {}
        row.update(texts=[[it.get('text'), it.get('score')] for it in ans.get('items') or []], vins=vins,
                   best_vin=best['vin'] if best else None, vin_check_ok=best['check_digit_ok'] if best else None,
                   max_rss_mb=lam.get('maxrss_mb'), function_init_s=lam.get('init_s'), backend=ans.get('backend'))
    row['status'] = ans.get('status')
    row['error'] = None
    for k in CONTRACT:
        row[k] = ans.get(k)
    return row


def parse_report(text):
    out = {}
    for k, rx in REPORT_RE.items():
        m = list(rx.finditer(text or ''))
        if m:
            out[k] = float(m[-1].group(1))
    return out


# ---------------------------------------------------------------- fakecloud
class Fakecloud:
    platform = 'standin-fakecloud'

    def __init__(self, a, memory_mb, cpuset):
        import boto3
        from botocore.config import Config
        self.a, self.memory, self.cpuset = a, memory_mb, cpuset
        cfg = Config(read_timeout=a.timeout + 120, connect_timeout=10, retries={'max_attempts': 0})
        kw = dict(endpoint_url=a.fakecloud, region_name=REGION, aws_access_key_id='test', aws_secret_access_key='test')
        self.lam = boto3.client('lambda', config=cfg, **kw)
        self.ecr = boto3.client('ecr', **kw)
        self.fn = re.sub(r'[^A-Za-z0-9-_]', '-', f'sb-{a.image.split(":")[-1]}-{memory_mb}-{a.tag or "x"}')[:64]
        self.gen = 0
        self.seen = set()
        self.limits = []

    def push(self):
        repo, _, tag = self.a.image.partition(':')
        repo = repo.split('/')[-1]
        tag = tag or 'latest'
        try:
            self.ecr.create_repository(repositoryName=repo)
        except self.ecr.exceptions.RepositoryAlreadyExistsException:
            pass
        tok = self.ecr.get_authorization_token()['authorizationData'][0]
        user, pw = base64.b64decode(tok['authorizationToken']).decode().split(':', 1)
        reg = self.a.fakecloud.split('://', 1)[-1].rstrip('/')
        subprocess.run(['docker', 'login', '-u', user, '--password-stdin', reg], input=pw, text=True,
                       capture_output=True, check=True)
        local = f'{reg}/{repo}:{tag}'
        sh('docker', 'tag', self.a.image, local)
        sh('docker', 'push', '-q', local, timeout=3600)
        return f'{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com/{repo}:{tag}'

    def env(self):
        v = {'STANDIN_CPUSET': self.cpuset, 'STANDIN_GEN': str(self.gen)}
        if self.a.exact_memory:
            v['STANDIN_EXACT_MEMORY'] = '1'
        v.update(self.a.env)
        return {'Variables': v}

    def wait(self):
        for _ in range(600):
            c = self.lam.get_function_configuration(FunctionName=self.fn)
            if c.get('State', 'Active') != 'Pending' and c.get('LastUpdateStatus', 'Successful') != 'InProgress':
                return c
            time.sleep(0.5)
        raise RuntimeError('function stayed Pending')

    def start(self):
        uri = self.push()
        try:
            self.lam.delete_function(FunctionName=self.fn)
        except Exception:
            pass
        self.kill_containers()
        self.lam.create_function(FunctionName=self.fn, Role=ROLE, PackageType='Image', Code={'ImageUri': uri},
                                 MemorySize=self.memory, Timeout=self.a.timeout, Architectures=['x86_64'],
                                 Environment=self.env())
        self.wait()
        return uri

    def new_environment(self):
        """A changed environment variable: fakecloud starts a new container on the next call."""
        self.kill_containers()
        self.gen += 1
        self.lam.update_function_configuration(FunctionName=self.fn, Environment=self.env())
        self.wait()

    def containers(self):
        # only containers of fakecloud's ECR images; inspect one by one, since other users' containers
        # may vanish between ps and inspect
        lines = sh('docker', 'ps', '-a', '--no-trunc', '--format', '{{.ID}} {{.Image}}').splitlines()
        out = []
        for ln in lines:
            cid, _, image = ln.partition(' ')
            if '.dkr.ecr.' not in image and ':4566/' not in image:
                continue
            r = subprocess.run(['docker', 'inspect', cid], capture_output=True, text=True)
            if r.returncode:
                continue
            c = json.loads(r.stdout)[0]
            if f'AWS_LAMBDA_FUNCTION_NAME={self.fn}' in (c['Config'].get('Env') or []):
                out.append(c)
        return out

    def kill_containers(self):
        for c in self.containers():
            subprocess.run(['docker', 'rm', '-f', c['Id']], capture_output=True)

    def check_limits(self):
        """docker inspect of every function container not yet checked: CPU and memory limits."""
        for c in self.containers():
            if c['Id'] in self.seen:
                continue
            self.seen.add(c['Id'])
            hc = c['HostConfig']
            lim = {'nano_cpus': hc.get('NanoCpus'), 'cpuset': hc.get('CpusetCpus'),
                   'memory_mb': round((hc.get('Memory') or 0) / 2 ** 20), 'swap_mb': round((hc.get('MemorySwap') or 0) / 2 ** 20)}
            self.limits.append(lim)
            cpus, visible, cpuset = cpu_limits(self.memory, self.cpuset)
            bad_mem = self.a.exact_memory and (lim['memory_mb'] != self.memory or lim['swap_mb'] != self.memory)
            if abs((lim['nano_cpus'] or 0) / 1e9 - cpus) > 0.002 or lim['cpuset'] != cpuset or bad_mem:
                raise SystemExit(f'function container limits wrong: {lim} (want cpus {cpus}, cpuset {cpuset}'
                                 f'{", memory " + str(self.memory) if self.a.exact_memory else ""}); is fakecloud '
                                 'running with FAKECLOUD_CONTAINER_CLI=tools/fakecloud_cpu_docker.sh (current copy)?')
            return lim
        return None

    def invoke(self, event):
        t0 = time.perf_counter()
        r = self.lam.invoke(FunctionName=self.fn, Payload=json.dumps(event).encode(), LogType='Tail')
        body = r['Payload'].read()
        total = (time.perf_counter() - t0) * 1000
        log = base64.b64decode(r.get('LogResult') or b'').decode(errors='replace')
        rep = parse_report(log)
        try:
            ans = json.loads(body)
        except Exception:
            ans = {'errorMessage': body[:300].decode(errors='replace')}
        if r.get('FunctionError'):
            ans = {'errorMessage': f"{r['FunctionError']}: {(ans.get('errorMessage') if isinstance(ans, dict) else ans)}"}
        return ans, rep, total, log

    def stop(self):
        self.kill_containers()
        try:
            self.lam.delete_function(FunctionName=self.fn)
        except Exception:
            pass


# ---------------------------------------------------------------- plain container + RIE
class Rie:
    platform = 'standin-rie'

    def __init__(self, a, memory_mb, cpuset):
        self.a, self.memory, self.cpuset = a, memory_mb, cpuset
        self.name = re.sub(r'[^A-Za-z0-9_.-]', '-', f'sb-rie-{a.image.split(":")[-1]}-{memory_mb}-{a.tag or "x"}')
        self.port = a.port or (19000 + (int(hashlib.md5(self.name.encode()).hexdigest(), 16) % 900))
        self.limits = []
        self.reports = 0
        self.init_ms = None

    def start(self):
        self.new_environment()
        return self.a.image

    def new_environment(self):
        self.stop()
        cpus, visible, cpuset = cpu_limits(self.memory, self.cpuset)
        envs = []
        for k, v in {'AWS_LAMBDA_FUNCTION_MEMORY_SIZE': self.memory, 'AWS_LAMBDA_FUNCTION_TIMEOUT': self.a.timeout,
                     **self.a.env}.items():
            envs += ['-e', f'{k}={v}']
        sh('docker', 'run', '-d', '--name', self.name, '--memory', f'{self.memory}m', '--memory-swap', f'{self.memory}m',
           '--cpus', str(cpus), '--cpuset-cpus', cpuset, '-p', f'127.0.0.1:{self.port}:8080', *envs, self.a.image)
        hc = json.loads(sh('docker', 'inspect', self.name))[0]['HostConfig']
        self.limits.append({'nano_cpus': hc.get('NanoCpus'), 'cpuset': hc.get('CpusetCpus'),
                            'memory_mb': round(hc['Memory'] / 2 ** 20), 'swap_mb': round(hc['MemorySwap'] / 2 ** 20)})
        self.reports, self.init_ms = 0, None
        url = f'http://127.0.0.1:{self.port}/'
        for _ in range(100):  # wait until RIE listens
            try:
                urllib.request.urlopen(url, timeout=1)
            except urllib.error.HTTPError:
                return
            except Exception:
                time.sleep(0.1)

    def check_limits(self):
        return None

    def logs(self):
        r = subprocess.run(['docker', 'logs', self.name], capture_output=True, text=True)
        return r.stdout + r.stderr

    def peak_mb(self):
        r = subprocess.run(['docker', 'exec', self.name, 'cat', '/sys/fs/cgroup/memory.peak'], capture_output=True, text=True)
        return round(int(r.stdout) / 2 ** 20) if r.returncode == 0 and r.stdout.strip().isdigit() else None

    def invoke(self, event):
        url = f'http://127.0.0.1:{self.port}/2015-03-31/functions/function/invocations'
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=json.dumps(event).encode()),
                                        timeout=self.a.timeout + 120) as r:
                body = r.read()
        except Exception as ex:
            body = json.dumps({'errorMessage': f'{type(ex).__name__}: {ex}'}).encode()
        total = (time.perf_counter() - t0) * 1000
        log = self.logs()
        reports = [ln for ln in log.splitlines() if ln.startswith('REPORT')]
        rep = parse_report(reports[-1]) if len(reports) > self.reports else {}
        cold = self.reports == 0
        self.reports = len(reports)
        rep.pop('max_used', None)  # RIE always reports MemorySize here
        rep.pop('init', None)      # and about 0.06 ms here; init is in INIT REPORT
        m = INIT_REPORT_RE.search(log)
        if cold and m:
            rep['init'] = float(m.group(1))
        state = json.loads(sh('docker', 'inspect', self.name))[0]['State']
        try:
            ans = json.loads(body)
        except Exception:
            ans = {'errorMessage': body[:300].decode(errors='replace')}
        if state.get('OOMKilled') or 'signal: killed' in log[-3000:] or 'Runtime exited' in str(ans):
            ans = {'errorMessage': f'out of memory or runtime killed (OOMKilled={state.get("OOMKilled")}): '
                                   f'{ans.get("errorMessage") if isinstance(ans, dict) else ans}'}
        rep['cgroup_peak_mb'] = self.peak_mb()
        return ans, rep, total, log

    def stop(self):
        subprocess.run(['docker', 'rm', '-f', self.name], capture_output=True)


# ---------------------------------------------------------------- runs
class Run:
    """A run folder that may be resumed (results.jsonl opened for appending)."""

    def __init__(self, run_id, meta, runs_dir, resume):
        self.dir = Path(runs_dir) / run_id
        self.rows = []
        if self.dir.exists() and (self.dir / 'run.json').exists():
            old, self.rows = runlib.load_run(self.dir)
            if old.get('finished_at'):
                raise SystemExit(f'{self.dir} is finished; a finished run is never changed. Pick another --run-id')
            if not resume:
                raise SystemExit(f'{self.dir} exists; pass --resume to continue it')
            for k in ('engine', 'platform', 'memory_mb', 'pipeline', 'role'):
                if old.get(k) != meta.get(k) and meta.get(k) is not None:
                    raise SystemExit(f'--resume: {k} differs ({old.get(k)!r} in the run, {meta.get(k)!r} now)')
            old.setdefault('sessions', []).append({'started_at': runlib.now(), 'host': runlib.host_info(),
                                                   'settings': meta.get('settings'), 'cpuset': meta.get('cpuset')})
            self.meta = old
        else:
            self.dir.mkdir(parents=True, exist_ok=True)
            self.meta = {'run_id': run_id, 'started_at': runlib.now(), 'host': runlib.host_info(), **meta}
        self.write_meta()
        self.f = open(self.dir / 'results.jsonl', 'a', encoding='utf-8')

    def write_meta(self):
        (self.dir / 'run.json').write_text(json.dumps(self.meta, indent=1, default=str), encoding='utf-8')

    def add(self, row):
        self.rows.append(row)
        self.f.write(json.dumps(row, default=str) + '\n')
        self.f.flush()

    def close(self, finish, **extra):
        self.f.close()
        self.meta.update(extra, rows=len(self.rows))
        if finish:
            self.meta['finished_at'] = runlib.now()
        self.write_meta()


def call(stand, photo, event, size, repeat, memory, kind):
    ans, rep, total, log = stand.invoke(event)
    row = {'photo': photo, 'repeat': repeat, **row_from_answer(ans, kind)}
    row.update(handler_ms=rep.get('duration'), billed_ms=rep.get('billed'), total_ms=round(total, 1),
               cold='init' in rep, init_ms=rep.get('init'), memory_mb=int(rep.get('memory') or memory),
               request_bytes=size)
    if rep.get('cgroup_peak_mb') is not None:
        row['cgroup_peak_mb'] = rep['cgroup_peak_mb']
    if row['error'] and not rep:
        row['log_tail'] = log[-400:]
    return row


def summary(rows):
    warm = [r['handler_ms'] for r in rows if not r.get('cold') and r.get('handler_ms') is not None and not r.get('error')]
    inits = [r['init_ms'] for r in rows if r.get('cold') and r.get('init_ms') is not None]
    rss = [r['max_rss_mb'] for r in rows if r.get('max_rss_mb') is not None]
    errs = sum(1 for r in rows if r.get('error'))
    s = f'{len(rows)} calls, {errs} errors'
    if warm:
        s += f', warm median {statistics.median(warm):.0f} ms, max {max(warm):.0f} ms'
    if inits:
        s += f', {len(inits)} cold, init median {statistics.median(inits):.0f} ms'
    if rss:
        s += f', peak RSS {max(rss):.0f} MB'
    return s


def offline_check(a, photo_path):
    """The handler answers with no network and a read-only file system except /tmp."""
    raw = photo_path.read_bytes()
    event, _ = make_event(raw, a.event, a.params)
    code = ('import json, sys, handler; e = json.load(sys.stdin); r = handler.handler(e, None); '
            'print(json.dumps({k: r.get(k) for k in ("text", "status", "kind", "reason")}))')
    # the Python handler images; the candidate's Rust image (engine vinread, no Python) answers one
    # event with its own binary: /var/runtime/bootstrap --event <file>
    entry = ['--entrypoint', 'python', a.image, '-c', code]
    if a.engine == 'vinread':
        entry = ['--entrypoint', '/var/runtime/bootstrap', a.image, '--event', '/dev/stdin']
    # on the run's own cores with its CPU share, so it can't slow down runs beside it on other cores
    cpus, _, cpuset = cpu_limits(max(a.memory, 1769), a.cpuset)
    r = subprocess.run(['docker', 'run', '--rm', '-i', '--network', 'none', '--read-only', '--tmpfs', '/tmp:rw,size=512m',
                        '--cpus', str(cpus), '--cpuset-cpus', cpuset, *entry], input=json.dumps(event), capture_output=True,
                       text=True, timeout=900)
    last = (r.stdout.strip().splitlines() or [''])[-1]
    ok = False
    if r.returncode == 0 and last.startswith('{'):
        ans = json.loads(last)
        if isinstance(ans.get('body'), str) and ans['body'].startswith('{'):
            ans = json.loads(ans['body'])     # an API Gateway response
        last = json.dumps({k: ans.get(k) for k in ('text', 'status', 'kind', 'reason')})
        ok = ans.get('status') in ('ok', 'review', 'retake')
    return ok, last if ok else (r.stdout[-300:] + r.stderr[-1200:])


def pipeline_name(a, stand, first_answer_backend):
    if a.pipeline:
        return a.pipeline
    if first_answer_backend:
        return f'{first_answer_backend} (lambda/handler.py)'
    return f'{a.engine} ({a.image})'


def find_min(a, root, photos):
    """Smallest MemorySize (RIE, exact cap) at which init and every probe photo succeed."""
    cfg = json.loads((HERE.parent / 'config' / 'acceptance.json').read_text())
    sizes = [m for m in (a.sizes or cfg['memory_sizes_to_try_mb']) if a.min_from <= m <= a.min_to]
    results = {}

    def probe(m):
        stand = Rie(a, m, a.cpuset)
        stand.start()
        out = {'memory_mb': m, 'calls': []}
        try:
            for i, p in enumerate(photos):
                event, size = make_event((root / p).read_bytes(), a.event, a.params)
                row = call(stand, p, event, size, 0, m, a.event)
                out['calls'].append({k: row.get(k) for k in ('photo', 'status', 'error', 'handler_ms', 'init_ms',
                                                             'max_rss_mb', 'cgroup_peak_mb', 'total_ms')})
                print(f'  {m} MB {p}: {row.get("error") or row.get("status")} {row.get("handler_ms")} ms '
                      f'rss {row.get("max_rss_mb")} cgroup {row.get("cgroup_peak_mb")}', flush=True)
                if row.get('error'):
                    out['works'] = False
                    return out
            out['works'] = True
            return out
        finally:
            stand.stop()

    lo, hi = -1, len(sizes) - 1   # sizes[hi] assumed to work; check it first
    results[sizes[hi]] = probe(sizes[hi])
    if not results[sizes[hi]]['works']:
        return {'image': a.image, 'smallest_working_mb': None, 'probes': results}
    while hi - lo > 1:
        mid = (lo + hi) // 2
        results[sizes[mid]] = probe(sizes[mid])
        if results[sizes[mid]]['works']:
            hi = mid
        else:
            lo = mid
    return {'image': a.image, 'smallest_working_mb': sizes[hi], 'probe_photos': photos,
            'probes': {str(k): v for k, v in sorted(results.items())}}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('photo_root', nargs='?', default=str(runlib.PHOTO_ROOT), help='folder holding inspection/ and web/')
    ap.add_argument('--image', required=True, help='local Docker image, e.g. vin-ocr:rapid')
    ap.add_argument('--engine', help='engine name for the run (rapid, paddle, doctr, easyocr, tesseract, pc-reader, ...)')
    ap.add_argument('--event', choices=['bench', 'pc-reader'], default='bench')
    ap.add_argument('--params', type=json.loads, default={}, help='bench event params (JSON), e.g. {"rotate": "auto"}')
    ap.add_argument('--env', type=json.loads, default={}, help='extra function environment variables (JSON)')
    ap.add_argument('--memory', type=int, default=3008, help='MemorySize in MB')
    ap.add_argument('--timeout', type=int, default=None, help='function Timeout in s (default 60 at >= 1,769 MB, else 900)')
    ap.add_argument('--cpuset', help='first core to use (e.g. 4): the function gets ceil(M/1769) cores from there')
    ap.add_argument('--exact-memory', action='store_true', help='fakecloud: memory limit exactly MemorySize (no /tmp allowance)')
    ap.add_argument('--rie', action='store_true', help='plain container + RIE (standin-rie) instead of fakecloud')
    ap.add_argument('--fakecloud', default='http://127.0.0.1:4566')
    ap.add_argument('--port', type=int, help='RIE host port (default: derived from the container name)')
    ap.add_argument('--repeats', type=int, default=1, help='warm calls per photo')
    ap.add_argument('--cold', type=int, default=10, help='cold starts (new environments) to measure')
    ap.add_argument('--photos', help='file with photo paths relative to photo_root, one per line')
    ap.add_argument('--limit', type=int, help='only the first N photos (smoke tests)')
    ap.add_argument('--spread', action='store_true', help='with --limit: spread the N photos over the set')
    ap.add_argument('--run-id')
    ap.add_argument('--role', default='historical', choices=['baseline', 'candidate', 'historical'])
    ap.add_argument('--pipeline', help='pipeline name (default: the backend the function reports)')
    ap.add_argument('--notes', default='')
    ap.add_argument('--host-note', default='the timing host')
    ap.add_argument('--runs-dir', default=str(runlib.RUNS))
    ap.add_argument('--resume', action='store_true')
    ap.add_argument('--hold-open', action='store_true', help='do not finish the run (more photos may join later)')
    ap.add_argument('--skip-offline-check', action='store_true')
    ap.add_argument('--offline-check', action='store_true', help='only run the offline check and exit')
    ap.add_argument('--find-min', action='store_true', help='find the smallest working MemorySize with RIE')
    ap.add_argument('--min-from', type=int, default=128)
    ap.add_argument('--min-to', type=int, default=3008)
    ap.add_argument('--out', help='--find-min: JSON file to write')
    ap.add_argument('--sizes', type=lambda s: [int(x) for x in s.split(',')],
                    help='--find-min: MemorySizes to try (default: memory_sizes_to_try_mb in config/acceptance.json)')
    ap.add_argument('--probe', type=int, default=6, help='--find-min: probe with the N photos with the most pixels')
    ap.add_argument('--tag', help='suffix for function/container names (parallel runs of one image)')
    a = ap.parse_args()
    import signal  # stop cleanly (function containers removed, run left resumable) on TERM or INT
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    signal.signal(signal.SIGINT, signal.default_int_handler)
    root = Path(a.photo_root)
    if a.timeout is None:
        a.timeout = 60 if a.memory >= MB_PER_VCPU else 900
    photos = photo_list(root, a)
    if not photos:
        raise SystemExit(f'no photos under {root}')

    if a.offline_check:
        ok, detail = offline_check(a, root / photos[0])
        print('OFFLINE OK' if ok else 'OFFLINE FAILED', detail)
        sys.exit(0 if ok else 1)
    if a.find_min:
        if a.probe and len(photos) > a.probe:  # the photos with the most pixels as sent (the heaviest calls)
            from PIL import Image

            def area(p):
                try:
                    w, h = Image.open(root / p).size
                except Exception:
                    return 0
                s = min(1.0, 1600 / max(w, h))
                return w * h * s * s
            photos = sorted(photos, key=area, reverse=True)[:a.probe]
        res = find_min(a, root, photos)
        print(json.dumps({k: v for k, v in res.items() if k != 'probes'}))
        if a.out:
            Path(a.out).write_text(json.dumps(res, indent=1))
        return

    if not (a.run_id and a.engine):
        raise SystemExit('--run-id and --engine are needed for a run')
    offline = None
    if not a.skip_offline_check:
        offline, detail = offline_check(a, root / photos[0])
        print(f'offline check: {"passed" if offline else "FAILED"} {detail[:200]}', flush=True)
    cpus, visible, cpuset = cpu_limits(a.memory, a.cpuset)
    stand = (Rie if a.rie else Fakecloud)(a, a.memory, cpuset)
    settings = {'upload_size': 1600, 'event': a.event, 'params': a.params, 'env': a.env, 'repeats': a.repeats,
                'cold_target': a.cold, 'timeout_s': a.timeout, 'cpuset': cpuset, 'exact_memory': bool(a.exact_memory),
                'warmup': 'one discarded call per environment (first photo)'}
    meta = {'role': a.role, 'engine': a.engine, 'platform': stand.platform, 'memory_mb': a.memory, 'arch': 'x86_64',
            'cpus': cpus, 'visible_cpus': visible, 'offline': offline, 'package_mb': image_mb(a.image),
            'image': a.image, 'image_id': sh('docker', 'image', 'inspect', '-f', '{{.Id}}', a.image),
            'settings': settings, 'cpuset': cpuset, 'pipeline': a.pipeline,
            'photo_set': runlib.photo_set([(None, p) for p in photos], root),
            'notes': f'host {a.host_note}. ' + a.notes}
    run = Run(a.run_id, meta, a.runs_dir, a.resume)
    if run.meta.get('offline') is None or offline is False:
        run.meta['offline'] = offline
    if a.resume:
        run.meta['photo_set'] = meta['photo_set']
    done = {(r['photo'], r.get('repeat', 0)) for r in run.rows if not r.get('cold')}
    calls_per_photo = {}
    for r in run.rows:
        calls_per_photo[r['photo']] = calls_per_photo.get(r['photo'], 0) + 1
    todo = [(p, k) for p in photos for k in range(a.repeats) if (p, k) not in done]
    cold_done = sum(1 for r in run.rows if r.get('cold') and r.get('init_ms') is not None)
    print(f'{run.dir}: {len(photos)} photos, {len(todo)} warm calls and {max(0, a.cold - cold_done)} cold starts to do',
          flush=True)

    events = {}

    def event_for(p):
        if p not in events:
            events.clear()  # keep one event in memory
            events[p] = make_event((root / p).read_bytes(), a.event, a.params)
        return events[p]

    try:
        stand.start()
        if todo:
            # one discarded warm-up per environment: the cold call (init) on the first photo
            ev, size = event_for(photos[0])
            warm = call(stand, photos[0], ev, size, -1, a.memory, a.event)
            lim = stand.check_limits()
            print(f'warm-up: {warm.get("error") or warm.get("status")} init {warm.get("init_ms")} ms, '
                  f'limits {lim or stand.limits[-1:]}', flush=True)
            if not run.meta.get('pipeline'):
                run.meta['pipeline'] = pipeline_name(a, stand, warm.get('backend'))
                run.write_meta()
            t_last = time.time()
            for i, (p, k) in enumerate(todo):
                ev, size = event_for(p)
                row = call(stand, p, ev, size, k, a.memory, a.event)
                if row['cold']:  # the environment was replaced (idle reaper, crash): count it as a cold sample
                    row['note'] = 'unplanned new environment'
                    stand.check_limits()
                run.add(row)
                calls_per_photo[p] = calls_per_photo.get(p, 0) + 1
                if row.get('error') and a.rie:  # RIE: start a new container after a crash
                    stand.new_environment()
                if time.time() - t_last > 60 or i == len(todo) - 1:
                    print(f'  warm {i + 1}/{len(todo)}: {summary(run.rows)}', flush=True)
                    t_last = time.time()
        # cold starts: new environments, photos spread over the set (re-calls also show determinism)
        for j in range(cold_done, a.cold):
            stand.new_environment()
            p = photos[(j * max(1, len(photos) // max(1, a.cold)) + 1) % len(photos)]
            ev, size = event_for(p)
            row = call(stand, p, ev, size, calls_per_photo.get(p, 0) + a.repeats, a.memory, a.event)
            calls_per_photo[p] = calls_per_photo.get(p, 0) + 1
            lim = stand.check_limits()
            row['note'] = 'cold sample'
            run.add(row)
            print(f'  cold {j + 1}/{a.cold}: init {row.get("init_ms")} ms, Duration {row.get("handler_ms")} ms, '
                  f'{row.get("error") or row.get("status")} {lim or ""}', flush=True)
    finally:
        stand.stop()
        missing = [p for p in photos if not any(r['photo'] == p and not r.get('cold') for r in run.rows)]
        cold_now = sum(1 for r in run.rows if r.get('cold') and r.get('init_ms') is not None)
        complete = not missing and cold_now >= a.cold
        run.meta['container_limits'] = (run.meta.get('container_limits') or []) + stand.limits[:3]
        run.close(finish=complete and not a.hold_open)
        print(f'{run.dir}: {summary(run.rows)}; {"finished" if complete and not a.hold_open else "left open (resume later)"}')


if __name__ == '__main__':
    main()
