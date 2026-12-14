#!/usr/bin/env python3
r"""
Local OCR test bench: a web page like the "reference OCR service", but running your
own OCR engines (RapidOCR, PaddleOCR, docTR, EasyOCR, Tesseract) on this PC. Photos never
leave it, and no API key is needed.

It needs ocr_bench_csv.py next to it. Start it from the repo root with the repo's Python:
  .venv/bin/python tools/ocr_bench_server.py --photos data/vin             (Linux/macOS)
  .venv\Scripts\python.exe tools\ocr_bench_server.py --photos data\vin  (Windows)
The page opens at http://localhost:8000 (add --no-browser to stop that). Ctrl+C stops it.

Options:
  --photos DIR    folder of test photos to browse on the page (subfolders become sets)
  --truth CSV     ground truth (the specification's file,text,... CSV, e.g. data/vin/web_labels_seed.csv, or
                  photo,truth): the page shows whether each engine read the true value
  --port 8000     another port, if 8000 is taken
  --preload       load every installed engine at start, instead of on first use
  plus the engine options of ocr_bench_csv.py: --det-side, --paddle-model, --paddle-lang,
  --tesseract-cmd, --tesseract-psm, --thresholds and the rest

"Download CSV" on the batch tab writes exactly the website's columns, in its order and quoting:
  photo, status, reasons, quality_verdict, sharpness, mean_luma, contrast, glare_frac,
  long_side, boxes, mean_conf, best_vin, vin_check_ok, total_s, handler_s, backend
"backend" names the engine and version that read the photo (the website writes apigw there).

Each engine runs in its own Python process and stays loaded, so only its first photo waits
for the model to load; that load time is shown separately and kept out of the timings.
"""
import argparse
import importlib.util
import json
import multiprocessing as mp
import signal
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ocr_bench_csv as bench  # noqa: E402  (the file next to this one)

LABELS = {'rapid': 'RapidOCR', 'paddle': 'PaddleOCR', 'doctr': 'docTR', 'easyocr': 'EasyOCR', 'tesseract': 'Tesseract'}
MODULES = {'rapid': ['rapidocr', 'rapidocr_onnxruntime'], 'paddle': ['paddleocr'], 'doctr': ['onnxtr', 'doctr'],
           'easyocr': ['easyocr'], 'tesseract': ['pytesseract']}
ENGINE_OPTS = ['rapid_params', 'paddle_lang', 'paddle_args', 'doctr_args', 'easyocr_args', 'tesseract_cmd',
               'tesseract_lang', 'tesseract_psm', 'det_side', 'paddle_model']
IMAGE_TYPES = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.bmp': 'image/bmp',
               '.webp': 'image/webp', '.tif': 'image/tiff', '.tiff': 'image/tiff', '.heic': 'image/heic',
               '.heif': 'image/heif'}
CHOICES = {'rotate': ['0', '90', '180', '270', 'auto'], 'mode': ['color', 'gray', 'clahe', 'invert'],
           'kind': ['vin', 'signage'], 'gate': ['report', 'enforce']}
APP = None  # set in main(); engine processes never use it


def json_default(o):
    return o.item() if hasattr(o, 'item') else str(o)


# ---------------------------------------------------------------- one engine, in its own process
def worker(engine, opts, thresholds, conn):
    """Load one engine, then read photos sent through conn until it sends None."""
    t = time.perf_counter()
    try:
        backend, run = bench.start_engine(engine, argparse.Namespace(**opts))
    except Exception as ex:  # not installed, or failed to start
        conn.send({'error': f'{type(ex).__name__}: {ex}'})
        return
    conn.send({'backend': backend, 'init_s': time.perf_counter() - t})
    while True:
        try:
            job = conn.recv()
        except (EOFError, KeyboardInterrupt):  # the bench stopped (Ctrl+C reaches every process)
            return
        if job is None:
            return
        raw, name, o = job
        try:
            r = bench.analyse_bytes(raw, name, run, backend, argparse.Namespace(upload_size=0, **o), thresholds)
            r['items'] = [{'text': txt, 'score': round(s, 4), 'box': b} for b, txt, s in r['items']]
            r['server_wall_s'] = r.pop('wall_s')
            conn.send(r)
        except Exception as ex:
            conn.send({'error': f'{type(ex).__name__}: {ex}'})


class Engine:
    """The web server's handle on one engine process: started on first use, then kept."""

    def __init__(self, key, opts, thresholds):
        self.key, self.label, self.opts, self.T = key, LABELS[key], opts, thresholds
        self.lock = threading.Lock()
        self.proc = self.conn = self.backend = self.error = self.init_s = None
        found = any(importlib.util.find_spec(m) is not None for m in MODULES[key])
        self.state = 'not loaded' if found else 'not installed'

    def info(self):
        return {'key': self.key, 'label': self.label, 'state': self.state, 'backend': self.backend,
                'init_s': self.init_s, 'error': self.error}

    def _ensure(self):
        """Start the process if it is not running (call with the lock held). True if it was started now."""
        if self.proc is not None and self.proc.is_alive():
            return False
        if self.state == 'not installed':
            raise RuntimeError(f'{self.label} is not installed in this Python')
        ctx = mp.get_context('spawn')
        mine, theirs = ctx.Pipe()
        self.state, self.error = 'loading', None
        print(f'[{self.label}] loading the model ...', flush=True)
        proc = ctx.Process(target=worker, args=(self.key, self.opts, self.T, theirs), daemon=True)
        proc.start()
        theirs.close()
        try:
            msg = mine.recv()
        except EOFError:
            proc.join(5)
            msg = {'error': f'its process stopped while loading (exit code {proc.exitcode})'}
        if 'error' in msg:
            self.proc = None
            self.state, self.error = 'failed', msg['error']
            print(f'[{self.label}] failed to start: {msg["error"]}', flush=True)
            raise RuntimeError(f'{self.label} failed to start: {msg["error"]}')
        self.proc, self.conn = proc, mine
        self.state, self.backend, self.init_s = 'ready', msg['backend'], round(msg['init_s'], 2)
        print(f'[{self.label}] ready: {self.backend}, loaded in {self.init_s:.1f} s', flush=True)
        return True

    def warm(self):
        with self.lock:
            cold = self._ensure()
        return {'backend': self.backend, 'init_s': self.init_s, 'cold': cold}

    def ocr(self, raw, name, o):
        with self.lock:
            self._ensure()
            t = time.perf_counter()
            try:
                self.conn.send((raw, name, o))
                r = self.conn.recv()
            except (EOFError, OSError):
                self.proc, self.state = None, 'stopped'
                raise RuntimeError(f'{self.label} stopped while reading this photo; it restarts on the next one')
            r['server_s'] = time.perf_counter() - t
            return r

    def stop(self):
        if self.proc is not None and self.proc.is_alive():
            try:
                self.conn.send(None)
                self.proc.join(3)
            except Exception:
                pass
            if self.proc.is_alive():
                self.proc.terminate()


# ---------------------------------------------------------------- the app
class App:
    def __init__(self, a, opts, thresholds):
        self.engines = {k: Engine(k, opts, thresholds) for k in LABELS}
        self.truth = bench.read_truth(a.truth) if a.truth else {}
        self.settings = {'det_side': a.det_side, 'paddle_model': a.paddle_model, 'paddle_lang': a.paddle_lang,
                         'tesseract_psm': a.tesseract_psm, 'thresholds_file': a.thresholds,
                         'truth_file': a.truth, 'truth_count': len(self.truth)}
        self.files, self.sets = {}, {}  # photo id ("set/name") -> path; set -> [names]
        if a.photos:
            root = Path(a.photos)
            if not root.is_dir():
                sys.exit(f'--photos: folder not found: {root}')
            for path, rel in bench.collect([root]):
                parent = Path(rel).parent.as_posix()
                set_name = root.name if parent == '.' else f'{root.name}/{parent}'
                self.sets.setdefault(set_name, []).append(path.name)
                self.files[f'{set_name}/{path.name}'] = path
            self.settings['photos'] = str(root)

    def info(self):
        return {'engines': [e.info() for e in self.engines.values()], 'settings': self.settings}

    def add_truth(self, r):
        t = self.truth.get(Path(r['name']).name)
        if t:
            g = bench.norm(t)
            best = bench.best_vin(r.get('vins') or [])
            r['truth'] = {'text': t, 'found': any(g in bench.norm(i['text']) for i in r['items']),
                          'best_vin_exact': bool(best and best['vin'] == g)}


class Handler(BaseHTTPRequestHandler):
    server_version = 'LocalOCRBench'

    def log_message(self, *args):  # keep the console for engine messages
        pass

    def reply(self, code, body, ctype='application/json'):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, default=json_default).encode()
        elif isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ('/', '/index.html'):
            return self.reply(200, PAGE, 'text/html; charset=utf-8')
        if u.path == '/api/info':
            return self.reply(200, APP.info())
        if u.path == '/api/images':
            return self.reply(200, APP.sets)
        if u.path.startswith('/img/'):
            f = APP.files.get(unquote(u.path[5:]))  # only photos found under --photos
            if not f:
                return self.reply(404, {'error': 'no such photo'})
            return self.reply(200, f.read_bytes(), IMAGE_TYPES.get(f.suffix.lower(), 'application/octet-stream'))
        self.reply(404, {'error': 'not found'})

    def do_POST(self):
        u = urlparse(self.path)
        q = {k: v[-1] for k, v in parse_qs(u.query).items()}
        eng = APP.engines.get(q.get('engine', ''))
        if eng is None:
            return self.reply(400, {'error': f'unknown engine {q.get("engine")!r}'})
        try:
            if u.path == '/api/warm':
                return self.reply(200, eng.warm())
            if u.path == '/api/ocr':
                n = int(self.headers.get('Content-Length') or 0)
                if not 0 < n <= 60_000_000:
                    return self.reply(400, {'error': 'send one photo of up to 60 MB'})
                raw = self.rfile.read(n)
                o = {k: q.get(k) if q.get(k) in v else v[0] for k, v in CHOICES.items()}
                o['max_side'] = int(q.get('max_side') or 0)
                o['min_score'] = float(q.get('min_score') or 0)
                r = eng.ocr(raw, q.get('name') or 'photo', o)
                if 'error' in r:
                    return self.reply(500, r)
                APP.add_truth(r)
                return self.reply(200, r)
        except Exception as ex:
            return self.reply(500, {'error': str(ex)})
        self.reply(404, {'error': 'not found'})


def main():
    global APP
    # Ctrl+C and a normal stop signal both end the bench cleanly (also when started from a
    # program that told it to ignore Ctrl+C)
    def stop_signal(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGINT, stop_signal)
    if hasattr(signal, 'SIGTERM'):
        signal.signal(signal.SIGTERM, stop_signal)
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], allow_abbrev=False,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--photos', help='folder of test photos to browse on the page (subfolders become sets)')
    ap.add_argument('--port', type=int, default=8000, help='port for the page (default 8000)')
    ap.add_argument('--host', default='127.0.0.1',
                    help='127.0.0.1 (default) = only this PC can open the page; 0.0.0.0 = others on your network too')
    ap.add_argument('--preload', action='store_true', help='load every installed engine at start')
    ap.add_argument('--no-browser', action='store_true', help='do not open the page in a browser')
    bench.add_engine_args(ap)
    a = ap.parse_args()

    thresholds = bench.load_thresholds(a.thresholds)
    APP = App(a, {k: getattr(a, k) for k in ENGINE_OPTS}, thresholds)
    try:
        server = ThreadingHTTPServer((a.host, a.port), Handler)
    except OSError as ex:
        sys.exit(f'Cannot use port {a.port} ({ex}). Is the bench already running? Or start it with --port 8001.')
    server.daemon_threads = True
    url = f'http://localhost:{a.port}/'
    usable = [e.label for e in APP.engines.values() if e.state != 'not installed']
    print(f'Local OCR test bench: {url}')
    print(f'Engines installed here: {", ".join(usable) or "none"}')
    if APP.sets:
        print(f'Photos: {sum(len(v) for v in APP.sets.values())} in {a.photos}')
    print('Models load on first use' + (' (loading all now)' if a.preload else '') + '. Ctrl+C stops the bench.')
    if a.preload:
        def preload():
            for e in APP.engines.values():
                if e.state != 'not installed':
                    try:
                        e.warm()
                    except Exception:
                        pass
        threading.Thread(target=preload, daemon=True).start()
    if not a.no_browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nStopping ...')
    finally:
        server.server_close()
        for e in APP.engines.values():
            e.stop()


# ---------------------------------------------------------------- the page
PAGE = r'''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Local OCR test bench</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--bg:#f5f6f8;--card:#fff;--ink:#1d2330;--mut:#667085;--line:#e2e5eb;--ok:#13805b;--warn:#b54708;--bad:#b42318;--acc:#2f5bd3}
@media(prefers-color-scheme:dark){:root{--bg:#11141b;--card:#1a1f2c;--ink:#e7eaf1;--mut:#98a1b3;--line:#2a3044;--ok:#4cc99a;--warn:#f0a35a;--bad:#f2766b;--acc:#7ea1ff}}
*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0;font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--bg);color:var(--ink);display:grid;grid-template-columns:260px minmax(0,1fr) 400px;height:100vh}
aside,main,#side{overflow:auto;padding:12px}aside{background:var(--card);border-right:1px solid var(--line)}#side{background:var(--card);border-left:1px solid var(--line)}
h1{font-size:15px;margin:0 0 2px}h2{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--mut);margin:14px 0 6px}.card h2{margin-top:0}
select,button,input{font:inherit;padding:5px 8px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--ink)}
button{cursor:pointer}button.pri{background:var(--acc);color:#fff;border-color:var(--acc)}button:disabled{opacity:.5;cursor:default}
.small{font-size:12px}.mut{color:var(--mut)}.ok{color:var(--ok)}.warn{color:var(--warn)}.bad{color:var(--bad)}
.drop{border:2px dashed var(--line);border-radius:8px;padding:10px;text-align:center;color:var(--mut);font-size:12.5px;margin-top:10px}.drop.hot{border-color:var(--acc)}
.eng{font-size:12.5px;padding:3px 0;border-bottom:1px solid var(--line)}.eng:last-child{border-bottom:0}
.list{margin-top:6px}.list div{padding:3px 6px;border-radius:5px;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:12.5px}
.list div:hover{background:var(--bg)}.list div.sel{background:var(--acc);color:#fff}
.bar{display:flex;gap:8px 12px;flex-wrap:wrap;align-items:center;margin-bottom:8px}.bar label{color:var(--mut);font-size:12px}
.tabs{display:flex;gap:4px;margin:8px 0 10px}.tabs button{border-radius:6px 6px 0 0}.tabs button.on{background:var(--acc);color:#fff;border-color:var(--acc)}
.stage{background:#000;border-radius:8px;overflow:hidden;display:inline-block;max-width:100%}canvas{display:block;max-width:100%;height:auto}
#msg{color:var(--mut);padding:24px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px;margin-bottom:10px;overflow-x:auto}
#cmpCard table{font-size:12px}#cmpCard th,#cmpCard td{padding:3px 4px}#cmpCard .badge{font-size:10.5px;padding:1px 5px;letter-spacing:.02em}#cmpCard td.vin{font-size:11.5px!important;letter-spacing:0}
.row{display:flex;justify-content:space-between;gap:8px;padding:3px 6px;border-radius:5px;font-size:13px}.row:hover,.row.hl{background:var(--bg)}
.row b{font-weight:600;word-break:break-all}.sc{font-variant-numeric:tabular-nums}
.vin{font:600 15px ui-monospace,Consolas,monospace;letter-spacing:.03em}.tag{font-size:11px;padding:1px 6px;border-radius:9px;border:1px solid currentColor;white-space:nowrap}
.badge{display:inline-block;font-weight:700;letter-spacing:.05em;padding:2px 10px;border-radius:6px;color:#fff;font-size:12.5px}
.badge.ok{background:var(--ok)}.badge.review{background:var(--warn)}.badge.retake,.badge.error{background:var(--bad)}
.kv{display:grid;grid-template-columns:auto auto;gap:2px 12px;font-size:13px;font-variant-numeric:tabular-nums}.kv>span:nth-child(odd){color:var(--mut)}
table{border-collapse:collapse;width:100%;font-size:12.5px}th,td{border-bottom:1px solid var(--line);padding:4px 7px;text-align:left;white-space:nowrap}
th{position:sticky;top:0;background:var(--card);color:var(--mut);font-weight:600}tbody tr{cursor:pointer}tbody tr:hover,tr.on{background:var(--bg)}
.tablewrap{overflow:auto;background:var(--card);border:1px solid var(--line);border-radius:8px;max-height:calc(100vh - 230px)}
.sum{display:flex;gap:8px 14px;flex-wrap:wrap;align-items:center;margin:4px 0 10px;font-size:13px}.sum .eng-l{font-weight:600;min-width:80px}
.sums>div{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:6px 10px;margin-bottom:6px}
.tiny{font-size:11px;padding:1px 6px;float:right}
.hist{display:grid;grid-template-columns:minmax(0,1fr) auto auto auto;gap:2px 10px;font-size:12.5px}.hist span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
</style></head><body>
<aside>
 <h1>Local OCR test bench</h1>
 <div class="mut small">Runs on this PC. Photos never leave it.</div>
 <div class="drop" id="drop">Drop photos here or <a href="#" id="pick">browse</a><br><span class="mut">several files = batch report</span>
  <input type="file" id="file" accept="image/*,.heic,.heif" multiple hidden></div>
 <h2>Engines</h2><div id="engs" class="mut small">...</div>
 <div id="dsbox" hidden><h2>Photos folder</h2>
  <select id="set" style="width:100%"></select>
  <button id="runall" style="margin-top:6px;width:100%">Run all in this set &rarr; report</button>
  <input id="filter" placeholder="filter by name" style="margin-top:6px;width:100%">
  <div class="list" id="list"></div></div>
</aside>
<main>
 <div class="bar">
  <label>Engine <select id="eng"></select></label>
  <label>Photo is <select id="kind"><option value="vin">VIN / HIN / serial plate</option><option value="signage">signage / label</option></select></label>
  <label>Quality gate <select id="gate"><option value="report">report only (always run OCR)</option><option value="enforce">skip OCR if retake</option></select></label>
  <label>Rotate <select id="rot"><option value="0">0&deg;</option><option value="90">90&deg;</option><option value="180">180&deg;</option><option value="270">270&deg;</option><option value="auto">auto (try all 4)</option></select></label>
  <label>Preprocess <select id="mode"><option value="color">colour</option><option value="gray">grey</option><option value="clahe">grey + CLAHE</option><option value="invert">inverted grey</option></select></label>
  <label>Upload size <select id="up"><option value="0">original</option><option value="2000">2000 px</option><option value="1600" selected>1600 px</option><option value="1280">1280 px</option><option value="960">960 px</option></select></label>
  <label>OCR max side <select id="ms"><option value="0">original</option><option value="1600">1600</option><option value="1280">1280</option><option value="960">960</option></select></label>
  <label>Min score <input type="number" id="minscore" value="0" min="0" max="1" step="0.05" style="width:64px"></label>
  <label><input type="checkbox" id="showtext" checked> labels</label>
  <button class="pri" id="go">Run</button>
 </div>
 <div class="mut small" id="settings"></div>
 <div class="tabs"><button id="t1" class="on">Single photo</button><button id="t2">Batch report <span id="bn"></span></button></div>
 <div id="single"><div id="msg">Pick a photo on the left, or drop one in.</div><div class="stage" id="stage" hidden><canvas id="cv"></canvas></div></div>
 <div id="batch" hidden>
  <div class="bar"><button id="csv">Download CSV</button><button id="stop" hidden>Stop</button><button id="clrb">Clear</button><span class="mut" id="bprog"></span></div>
  <div class="sums" id="bsum"></div>
  <div class="tablewrap"><table><thead><tr><th>photo</th><th>engine</th><th>status</th><th>reasons</th><th>sharpness</th><th>brightness</th><th>glare</th><th>boxes</th><th>conf</th><th>best VIN</th><th>truth</th><th>total s</th></tr></thead><tbody id="bt"></tbody></table></div>
 </div>
</main>
<section id="side">
 <div class="card" id="cmpCard" hidden><h2>All engines on this photo</h2><table><thead><tr><th>engine</th><th>status</th><th>best VIN</th><th>conf</th><th>s</th></tr></thead><tbody id="cmp"></tbody></table><div class="mut small" style="margin-top:4px">Click an engine to show its result.</div></div>
 <div class="card" id="statCard" hidden><h2>Result <span id="statEng" class="mut"></span></h2><div id="stat"></div></div>
 <div class="card" id="qCard" hidden><h2>Image quality <span class="mut" id="qms"></span></h2><div id="qflags"></div><div class="kv" id="qm" style="margin-top:6px"></div>
  <div class="mut small" style="margin-top:6px">First-guess thresholds (see ocr_bench_csv.py), not the website's. Treat flags as hints.</div></div>
 <div class="card"><h2>VIN candidates</h2><div id="vins" class="mut">&ndash;</div></div>
 <div class="card" id="truthCard" hidden><h2>Ground truth</h2><div id="truth"></div></div>
 <div class="card"><h2>Timing</h2><div class="kv" id="timing"></div></div>
 <div class="card"><h2>Text found <span id="n" class="mut"></span></h2><div id="items"></div></div>
 <div class="card"><h2>Run history <button id="clr" class="tiny">clear</button></h2><div id="hist" class="hist"></div></div>
</section>
<script>
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const col=s=>s>=.9?'#1fb67a':s>=.7?'#e3a008':'#e5484d';
const badge=s=>`<span class="badge ${esc(s)}">${esc(String(s).toUpperCase())}</span>`;
const bestVin=r=>(r.vins||[]).find(v=>v.check_digit_ok)||(r.vins||[])[0]||null;  // same rule as the website
const encPath=p=>p.split('/').map(encodeURIComponent).join('/');
let INFO=null,DATA={},cur=null,lastFile=null,view=null,busy=false,stopFlag=false,hl=-1,pending=false;
const H=[],B=[];
const label=k=>(INFO.engines.find(e=>e.key===k)||{}).label||k;
const usable=()=>INFO.engines.filter(e=>e.state!=='not installed').map(e=>e.key);
const chosen=()=>$('eng').value==='all'?usable():[$('eng').value];
const opts=()=>({rotate:$('rot').value,mode:$('mode').value,max_side:$('ms').value,min_score:$('minscore').value,kind:$('kind').value,gate:$('gate').value});

// ---------- start
async function init(){
 INFO=await (await fetch('/api/info')).json();
 const s=$('eng');
 INFO.engines.forEach(e=>{const o=new Option(e.label+(e.state==='not installed'?' (not installed)':''),e.key);o.disabled=e.state==='not installed';s.add(o)});
 s.add(new Option('All installed engines','all'));
 if(usable().length)s.value=usable()[0];
 const st=INFO.settings,bits=[];
 if(st.det_side)bits.push(`photos bigger than ${st.det_side} px: text detector on a ${st.det_side} px copy`);
 if(st.paddle_model)bits.push(`PaddleOCR ${st.paddle_model} models`);
 if(st.thresholds_file)bits.push(`quality thresholds from ${st.thresholds_file}`);
 if(st.truth_file)bits.push(`ground truth for ${st.truth_count} photos`);
 $('settings').textContent=bits.length?'Started with: '+bits.join(' · '):'Engines on default settings (start the bench with --det-side or --paddle-model to change).';
 renderEngines();
 DATA=await (await fetch('/api/images')).json();
 const keys=Object.keys(DATA);
 if(keys.length){$('dsbox').hidden=false;keys.forEach(k=>$('set').add(new Option(`${k} (${DATA[k].length})`,k)));$('set').onchange=fill;fill()}
}
function engState(e){
 if(e.state==='ready')return `<span class="ok">ready</span> <span class="mut">${esc(e.backend)} &middot; loaded in ${e.init_s} s</span>`;
 if(e.state==='loading')return '<span class="warn">loading model&hellip;</span>';
 if(e.state==='failed')return `<span class="bad">failed to start</span> <span class="mut">${esc(e.error)}</span>`;
 if(e.state==='not installed')return '<span class="mut">not installed in this Python</span>';
 if(e.state==='stopped')return '<span class="bad">stopped</span> <span class="mut">restarts on next use</span>';
 return '<span class="mut">loads on first use</span>';
}
function renderEngines(){$('engs').innerHTML=INFO.engines.map(e=>`<div class="eng"><b>${e.label}</b> ${engState(e)}</div>`).join('')}
async function refreshInfo(){try{INFO=await (await fetch('/api/info')).json();renderEngines()}catch(e){}}
setInterval(()=>{if(busy)refreshInfo()},1500);
function fill(){const k=$('set').value,f=$('filter').value.toLowerCase(),l=$('list');l.innerHTML='';
 DATA[k].filter(n=>!f||n.toLowerCase().includes(f)).forEach(n=>{const d=document.createElement('div');d.textContent=n;d.title=n;
  if(cur===k+'/'+n)d.classList.add('sel');
  d.onclick=()=>{[...l.children].forEach(c=>c.classList.remove('sel'));d.classList.add('sel');lastFile=null;cur=k+'/'+n;runSingle()};l.append(d)})}
$('filter').oninput=fill;

// ---------- one photo through one engine (same steps and timing as the website)
async function downscale(blob,side){if(!side)return blob;let bm;try{bm=await createImageBitmap(blob)}catch(e){return blob}
 const s=Math.min(1,side/Math.max(bm.width,bm.height));if(s===1){bm.close();return blob}
 const c=document.createElement('canvas');c.width=Math.round(bm.width*s);c.height=Math.round(bm.height*s);c.getContext('2d').drawImage(bm,0,0,c.width,c.height);bm.close();
 return new Promise(r=>c.toBlob(r,'image/jpeg',.88))}
async function srcBlob(src){return src.file||await (await fetch('/img/'+encPath(src.path))).blob()}
async function call(url,body){const r=await fetch(url,{method:'POST',body});const d=await r.json().catch(()=>({error:'HTTP '+r.status}));if(!r.ok||d.error)throw new Error(d.error||'HTTP '+r.status);return d}
const warm=e=>call('/api/warm?engine='+e);
async function analyse(src,engine){
 const t0=performance.now(),blob=await srcBlob(src),name=src.file?src.name:src.path,t1=performance.now();
 const sent=await downscale(blob,+$('up').value),t2=performance.now();
 const d=await call('/api/ocr?'+new URLSearchParams({engine,name,...opts()}),sent),t4=performance.now();
 d.wall_s=(t4-t0)/1000;d.name=name;d.engine=engine;d.src=src;
 d.client={read_ms:t1-t0,resize_ms:t2-t1,payload_kb:Math.round(sent.size/1024)};
 return d}
const errResult=(src,engine,msg)=>({name:src.file?src.name:src.path,engine,backend:label(engine),src,error:msg,status:'error',reasons:[msg],items:[],vins:[],wall_s:0});

// ---------- single photo
function tab(n){$('t1').classList.toggle('on',n===1);$('t2').classList.toggle('on',n===2);$('single').hidden=n!==1;$('batch').hidden=n!==2}
$('t1').onclick=()=>tab(1);$('t2').onclick=()=>tab(2);
function say(t){$('msg').hidden=false;$('msg').textContent=t}
async function runSingle(){
 const src=lastFile?{file:lastFile,name:lastFile.name}:cur?{path:cur}:null;if(!src)return;
 if(busy){pending=true;return}  // asked for while a run is going: start it right after
 busy=true;$('go').disabled=$('runall').disabled=true;tab(1);
 const engines=chosen();view={src,results:{},order:engines,shown:engines[0],bitmap:null};
 try{
  try{view.bitmap=await createImageBitmap(await downscale(await srcBlob(src),+$('up').value))}catch(e){view.bitmap=null}
  for(const [i,e] of engines.entries()){
   const n=engines.length>1?` (${i+1}/${engines.length})`:'';
   const st=(INFO.engines.find(x=>x.key===e)||{}).state;
   say(st==='ready'?`${label(e)}: reading the photo${n}`:`${label(e)}: loading the model, first use only${n}`);
   try{const w=await warm(e);refreshInfo();say(`${label(e)}: reading the photo${n}`);
    const d=await analyse(src,e);if(w.cold)d.load_s=w.init_s;view.results[e]=d;addHist(d)}
   catch(ex){view.results[e]=errResult(src,e,ex.message)}
   if(i===0||view.results[view.shown].error)view.shown=e;
   show(view.shown);renderCmp()}
 }finally{busy=false;$('go').disabled=$('runall').disabled=false;refreshInfo();afterRun()}}
function afterRun(){if(pending){pending=false;runSingle()}}
function renderCmp(){
 const c=$('cmpCard');c.hidden=!view||view.order.length<2;if(c.hidden)return;
 $('cmp').innerHTML=view.order.map(e=>{const r=view.results[e];if(!r)return `<tr><td>${label(e)}</td><td colspan="4" class="mut">waiting&hellip;</td></tr>`;
  const v=bestVin(r);return `<tr data-e="${e}" class="${e===view.shown?'on':''}"><td>${label(e)}</td><td>${badge(r.status)}</td>`+
  `<td class="vin" style="font-size:12.5px">${v?esc(v.vin)+(v.check_digit_ok?' <span class="ok">&check;</span>':''):'<span class="mut">&ndash;</span>'}</td>`+
  `<td>${r.mean_conf??''}</td><td>${r.wall_s?r.wall_s.toFixed(2):''}</td></tr>`}).join('');
 $('cmp').querySelectorAll('tr[data-e]').forEach(tr=>tr.onclick=()=>{view.shown=tr.dataset.e;show(view.shown);renderCmp()})}
function show(key){
 const r=view&&view.results[key];if(!r)return;
 $('msg').hidden=true;$('stage').hidden=!view.bitmap;if(!view.bitmap)say('This photo type cannot be shown in the browser; the results are on the right.');
 hl=-1;draw();
 $('statCard').hidden=false;$('statEng').textContent='· '+(r.backend||label(r.engine));
 $('stat').innerHTML=badge(r.status)+(r.skipped_ocr?' <span class="mut">OCR skipped by the quality gate</span>':'')+
  '<ul style="margin:8px 0 0;padding-left:18px">'+(r.reasons.length?r.reasons.map(x=>`<li>${esc(x)}</li>`).join(''):'<li class="ok">No issues found</li>')+'</ul>';
 const q=r.quality;$('qCard').hidden=!q;
 if(q){const m=q.metrics,T=q.thresholds||{};$('qms').textContent=`(${q.ms} ms)`;
  $('qflags').innerHTML=q.flags.length?q.flags.map(f=>`<div class="${f.level==='retake'?'bad':'warn'}">&#9679; ${esc(f.reason)}</div>`).join(''):'<div class="ok">&#9679; All quality checks pass</div>';
  const mk=(l,v,bad)=>`<span>${l}</span><span class="${bad?'warn':''}">${v}</span>`;
  $('qm').innerHTML=mk('Sharpness (Laplacian var)',`${m.sharpness} <span class="mut">(min ${T.blur_lap})</span>`,m.sharpness<T.blur_lap)+mk('Sharp tiles',`${Math.round(m.sharp_tile_frac*100)}%`,m.sharp_tile_frac<T.blur_tile_sharp)+
   mk('Directional ratio',m.motion_ratio,m.motion_ratio>T.motion_ratio)+mk('Mean brightness',m.mean_luma,m.mean_luma<T.dark_mean||m.mean_luma>T.bright_mean)+
   mk('Contrast (p95&minus;p5)',m.contrast,m.contrast<T.low_contrast)+mk('Glare (area / largest spot)',`${(m.glare_frac*100).toFixed(1)}% / ${(m.glare_blob*100).toFixed(1)}%`,m.glare_frac>T.glare_frac||m.glare_blob>T.glare_blob)+
   mk('Long side',m.long_side+' px',m.long_side<T.min_side)}
 const v=$('vins');v.innerHTML=r.vins.length?'':`<span class="mut">${r.error?'&ndash;':'No 17-character VIN found. Short serials and HINs show in the text list.'}</span>`;
 r.vins.forEach(x=>{const d=document.createElement('div');d.innerHTML=`<span class="vin">${esc(x.vin)}</span> <span class="tag ${x.check_digit_ok?'ok':'warn'}">${x.check_digit_ok?'check digit OK':'check digit fails'}</span>`;v.append(d)});
 const tc=$('truthCard');tc.hidden=!r.truth;
 if(r.truth)$('truth').innerHTML=`<div class="vin">${esc(r.truth.text)}</div><div class="${r.truth.found?'ok':'bad'}">${r.truth.found?'Found in OCR output':'Not found in OCR output'}</div>`+
  `<div class="${r.truth.best_vin_exact?'ok':'mut'}">${r.truth.best_vin_exact?'Best VIN is exactly right':'Best VIN is not an exact match'}</div>`;
 const t=r.timing,tr=Object.keys(r.tried||{}).length,K=(a,b)=>`<span>${a}</span><span>${b}</span>`;
 $('timing').innerHTML=r.error?K('Error',esc(r.error)):K('Total (browser)',r.wall_s.toFixed(2)+' s')+K('Engine process',r.server_s.toFixed(2)+' s')+K('OCR',t.ocr_s.toFixed(2)+' s')+
  (tr?K('All 4 rotations',t.total_ocr_s.toFixed(2)+' s'):'')+K('Quality checks',t.quality_ms+' ms')+K('Decode',t.decode_s.toFixed(3)+' s')+
  K('Image sent',`${r.orig_size.join('&times;')} &middot; ${r.client.payload_kb} KB`)+K('Rotation used',r.rotation+'&deg;')+
  (tr?Object.entries(r.tried).map(([k,x])=>K(k+'&deg; tried',`${x.n} boxes, ${x.chars} chars`)).join(''):'')+
  (r.load_s?K('Model load (first use)',r.load_s.toFixed(1)+' s, not counted above'):'');
 $('n').textContent=`(${r.items.length})`;const L=$('items');L.innerHTML='';
 r.items.forEach((it,i)=>{const d=document.createElement('div');d.className='row';d.innerHTML=`<b>${esc(it.text)}</b><span class="sc" style="color:${col(it.score)}">${it.score.toFixed(2)}</span>`;
  d.onmouseenter=()=>{hl=i;draw()};d.onmouseleave=()=>{hl=-1;draw()};L.append(d)})}
function draw(){
 const r=view&&view.results[view.shown],bm=view&&view.bitmap;if(!r||!bm)return;
 const rot=r.rotation||0,sw=rot%180?bm.height:bm.width,sh=rot%180?bm.width:bm.height,c=$('cv'),x=c.getContext('2d');
 c.width=sw;c.height=sh;x.save();x.translate(sw/2,sh/2);x.rotate(rot*Math.PI/180);x.drawImage(bm,-bm.width/2,-bm.height/2);x.restore();
 const k=r.orig_size?bm.width/r.orig_size[0]:1,lw=Math.max(2,sw/400),fs=Math.max(12,sw/55);x.font=`600 ${fs}px system-ui`;x.textBaseline='bottom';
 r.items.forEach((it,i)=>{const b=it.box.map(([px,py])=>[px*k,py*k]),cl=col(it.score);x.strokeStyle=cl;x.globalAlpha=hl<0||hl===i?1:.25;x.lineWidth=hl===i?lw*2:lw;
  x.beginPath();b.forEach(([px,py],j)=>j?x.lineTo(px,py):x.moveTo(px,py));x.closePath();x.stroke();
  if($('showtext').checked||hl===i){const tx=Math.min(...b.map(p=>p[0])),ty=Math.max(fs+2,Math.min(...b.map(p=>p[1])));const w=x.measureText(it.text).width+8;
   x.fillStyle='rgba(0,0,0,.75)';x.fillRect(tx,ty-fs-2,w,fs+4);x.fillStyle=cl;x.fillText(it.text,tx+4,ty)}});
 x.globalAlpha=1;[...$('items').children].forEach((d,i)=>d.classList.toggle('hl',i===hl))}
$('cv').addEventListener('mousemove',e=>{const r=view&&view.results[view.shown];if(!r||!view.bitmap)return;const c=$('cv'),b=c.getBoundingClientRect(),k=r.orig_size?view.bitmap.width/r.orig_size[0]:1;
 const px=(e.clientX-b.left)*c.width/b.width/k,py=(e.clientY-b.top)*c.height/b.height/k;let f=-1;
 r.items.forEach((it,i)=>{const xs=it.box.map(p=>p[0]),ys=it.box.map(p=>p[1]);if(px>=Math.min(...xs)&&px<=Math.max(...xs)&&py>=Math.min(...ys)&&py<=Math.max(...ys))f=i});if(f!==hl){hl=f;draw()}});
function addHist(r){H.unshift(r);if(H.length>12)H.pop();
 $('hist').innerHTML='<span class="mut">photo</span><span class="mut">engine</span><span class="mut">status</span><span class="mut">total</span>'+
  H.map(r=>`<span title="${esc(r.name)}">${esc(r.name.split('/').pop())}</span><span>${label(r.engine)}</span><span class="${r.status==='ok'?'ok':r.status==='retake'||r.status==='error'?'bad':'warn'}">${r.status}</span><span>${r.wall_s.toFixed(2)} s</span>`).join('')}
$('clr').onclick=()=>{H.length=0;$('hist').innerHTML=''};

// ---------- batch
async function runBatch(srcs){
 if(busy||!srcs.length)return;busy=true;stopFlag=false;tab(2);$('go').disabled=$('runall').disabled=true;$('stop').hidden=false;
 const engines=[],failed=[];
 try{
  for(const e of chosen()){$('bprog').textContent=`Loading ${label(e)} (first use can take a while)…`;
   try{await warm(e);engines.push(e)}catch(ex){failed.push(`${label(e)}: ${ex.message}`)}refreshInfo()}
  const total=srcs.length*engines.length;let i=0;
  outer:for(const s of srcs){for(const e of engines){if(stopFlag)break outer;i++;
   $('bprog').textContent=`Running ${i} / ${total}: ${label(e)}`+(failed.length?` · not started: ${failed.join('; ')}`:'');
   let d;try{d=await analyse(s,e)}catch(ex){d=errResult(s,e,ex.message)}
   B.push(d);addRow(d,B.length-1);renderSummary()}}
  $('bprog').textContent=(stopFlag?`Stopped after ${i} of ${total}`:`Done: ${srcs.length} photos × ${engines.length} engine${engines.length===1?'':'s'}`)+(failed.length?` · not started: ${failed.join('; ')}`:'');
 }finally{busy=false;$('go').disabled=$('runall').disabled=false;$('stop').hidden=true;refreshInfo();afterRun()}}
const pct=(w,q)=>w.length?w[Math.min(w.length-1,Math.floor(q*(w.length-1)+.5))].toFixed(2)+' s':'–';  // same rule as the website
function renderSummary(){
 $('bn').textContent=B.length?`(${B.length})`:'';const by={};B.forEach(r=>(by[r.engine]=by[r.engine]||[]).push(r));
 $('bsum').innerHTML=Object.entries(by).map(([e,rs])=>{const c={ok:0,review:0,retake:0,error:0};rs.forEach(r=>c[r.status]=(c[r.status]||0)+1);
  const w=rs.filter(r=>!r.error).map(r=>r.wall_s).sort((a,b)=>a-b),valid=rs.filter(r=>bestVin(r)&&bestVin(r).check_digit_ok).length,tr=rs.filter(r=>r.truth);
  return `<div class="sum"><span class="eng-l">${label(e)}</span><span>${badge('ok')} ${c.ok}</span><span>${badge('review')} ${c.review}</span><span>${badge('retake')} ${c.retake}</span>`+
   (c.error?`<span class="bad">errors ${c.error}</span>`:'')+`<span>valid-check-digit VIN: <b>${valid}</b></span><span>latency p50 <b>${pct(w,.5)}</b> &middot; p95 <b>${pct(w,.95)}</b></span>`+
   (tr.length?`<span>truth found <b>${tr.filter(r=>r.truth.found).length}/${tr.length}</b> &middot; best VIN exact <b>${tr.filter(r=>r.truth.best_vin_exact).length}/${tr.length}</b></span>`:'')+'</div>'}).join('')}
function addRow(r,i){const q=r.quality&&r.quality.metrics||{},v=bestVin(r),tr=document.createElement('tr');tr.dataset.i=i;
 tr.innerHTML=`<td title="${esc(r.name)}">${esc(r.name.split('/').pop().slice(0,34))}</td><td>${label(r.engine)}</td><td>${badge(r.status)}</td><td title="${esc((r.reasons||[]).join('; '))}">${esc((r.reasons||[]).join('; ').slice(0,70))}</td>`+
  `<td>${q.sharpness??''}</td><td>${q.mean_luma??''}</td><td>${q.glare_frac!=null?(q.glare_frac*100).toFixed(1)+'%':''}</td><td>${(r.items||[]).length}</td><td>${r.mean_conf??''}</td>`+
  `<td class="vin" style="font-size:12px">${v?esc(v.vin)+(v.check_digit_ok?' &check;':''):''}</td><td>${r.truth?(r.truth.best_vin_exact?'<span class="ok">exact</span>':r.truth.found?'<span class="warn">found</span>':'<span class="bad">no</span>'):''}</td><td>${r.wall_s?r.wall_s.toFixed(2):''}</td>`;
 tr.onclick=async()=>{const x=B[+tr.dataset.i];tab(1);view={src:x.src,results:{[x.engine]:x},order:[x.engine],shown:x.engine,bitmap:null};
  try{view.bitmap=await createImageBitmap(await downscale(await srcBlob(x.src),+$('up').value))}catch(e){}show(x.engine);renderCmp()};
 $('bt').append(tr)}
$('stop').onclick=()=>{stopFlag=true};
$('clrb').onclick=()=>{if(busy)return;B.length=0;$('bt').innerHTML='';renderSummary();$('bprog').textContent=''};
// Download CSV: exactly the website's columns, order, quoting and values
$('csv').onclick=()=>{const cols=['photo','status','reasons','quality_verdict','sharpness','mean_luma','contrast','glare_frac','long_side','boxes','mean_conf','best_vin','vin_check_ok','total_s','handler_s','backend'];
 const q=s=>'"'+String(s??'').replace(/"/g,'""')+'"';
 const lines=[cols.join(',')].concat(B.map(r=>{const m=r.quality&&r.quality.metrics||{},v=bestVin(r);
  return [r.name,r.status,(r.reasons||[]).join('; '),r.quality&&r.quality.verdict,m.sharpness,m.mean_luma,m.contrast,m.glare_frac,m.long_side,(r.items||[]).length,r.mean_conf,v&&v.vin,v&&v.check_digit_ok,r.wall_s,r.timing&&(r.timing.decode_s+r.timing.total_ocr_s).toFixed(3),r.backend].map(q).join(',')}));
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([lines.join('\n')],{type:'text/csv'}));a.download='bench_photo_check_report.csv';a.click()};
$('runall').onclick=()=>runBatch(DATA[$('set').value].map(n=>({path:$('set').value+'/'+n})));

// ---------- wiring
$('go').onclick=runSingle;$('showtext').onchange=draw;
['rot','mode','ms','up','kind','gate','minscore'].forEach(i=>$(i).onchange=()=>{if((cur||lastFile)&&$('eng').value!=='all')runSingle()});
$('eng').onchange=()=>{if((cur||lastFile)&&$('eng').value!=='all')runSingle()};
$('pick').onclick=e=>{e.preventDefault();$('file').click()};$('file').onchange=e=>{take([...e.target.files]);e.target.value=''};
['dragover','dragenter'].forEach(t=>$('drop').addEventListener(t,e=>{e.preventDefault();$('drop').classList.add('hot')}));
['dragleave','drop'].forEach(t=>$('drop').addEventListener(t,e=>{e.preventDefault();$('drop').classList.remove('hot')}));
$('drop').addEventListener('drop',e=>take([...e.dataTransfer.files]));
function take(fs){fs=fs.filter(f=>f.type.startsWith('image/')||/\.(heic|heif)$/i.test(f.name));if(!fs.length)return;
 if(fs.length>1)runBatch(fs.map(f=>({file:f,name:f.name})));else{lastFile=fs[0];cur=null;[...$('list').children].forEach(c=>c.classList.remove('sel'));runSingle()}}
init();
</script></body></html>
'''

if __name__ == '__main__':
    main()
