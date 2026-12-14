// A static server for demo/dist that applies the _headers file the way Cloudflare Pages does
// (only the rules this demo uses: "/*" and exact paths or "<dir>/*"), with Pages' MIME types.
//   node tests/serve.mjs [dir=dist] [port=8080]
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';

// optional 3rd argument: a folder served at /testphotos/ (test photos that are not in the demo)
const ROOT = path.resolve(process.argv[2] || 'dist'), PORT = +(process.argv[3] || 8080);
const EXTRA = process.argv[4] ? path.resolve(process.argv[4]) : null;
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'application/javascript', '.mjs': 'application/javascript', '.css': 'text/css',
  '.json': 'application/json', '.wasm': 'application/wasm', '.onnx': 'application/octet-stream', '.txt': 'text/plain; charset=utf-8',
  '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.gz': 'application/gzip', '.ext2': 'application/octet-stream' };

function rules() {
  const f = path.join(ROOT, '_headers'), out = [];
  if (!fs.existsSync(f)) return out;
  let cur = null;
  for (const line of fs.readFileSync(f, 'utf8').split('\n')) {
    if (!line.trim()) continue;
    if (!/^\s/.test(line)) { cur = { pat: line.trim(), headers: [] }; out.push(cur); }
    else if (cur) { const i = line.indexOf(':'); cur.headers.push([line.slice(0, i).trim(), line.slice(i + 1).trim()]); }
  }
  return out;
}
const RULES = rules();
const match = (pat, p) => (pat.endsWith('/*') ? p.startsWith(pat.slice(0, -1)) : pat === p);

http.createServer((req, res) => {
  const u = new URL(req.url, 'http://x');
  let p = decodeURIComponent(u.pathname);
  let f = EXTRA && p.startsWith('/testphotos/') ? path.join(EXTRA, p.slice(12)) : path.join(ROOT, p);
  if (!f.startsWith(ROOT) && !(EXTRA && f.startsWith(EXTRA))) { res.writeHead(403); return res.end(); }
  if (fs.existsSync(f) && fs.statSync(f).isDirectory()) f = path.join(f, 'index.html');
  for (const r of RULES) if (match(r.pat, p)) for (const [k, v] of r.headers) res.setHeader(k, v);
  if (!fs.existsSync(f)) { res.writeHead(404, { 'content-type': 'text/plain' }); return res.end('not found'); }
  const st = fs.statSync(f);
  res.setHeader('content-type', TYPES[path.extname(f).toLowerCase()] || 'application/octet-stream');
  res.setHeader('accept-ranges', 'bytes');
  const m = /^bytes=(\d+)-(\d*)$/.exec(req.headers.range || '');
  if (m) { // Range requests, as Pages serves them (the unkernel disks read by range)
    const a = +m[1], b = Math.min(m[2] ? +m[2] : st.size - 1, st.size - 1);
    if (a > b) { res.writeHead(416, { 'content-range': `bytes */${st.size}` }); return res.end(); }
    res.writeHead(206, { 'content-range': `bytes ${a}-${b}/${st.size}`, 'content-length': b - a + 1 });
    if (req.method === 'HEAD') return res.end();
    return fs.createReadStream(f, { start: a, end: b }).pipe(res);
  }
  res.setHeader('content-length', st.size);
  if (req.method === 'HEAD') return res.end();
  fs.createReadStream(f).pipe(res);
}).listen(PORT, '127.0.0.1', () => console.log(`serving ${ROOT} on http://127.0.0.1:${PORT}/`));
