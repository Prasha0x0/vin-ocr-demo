"""The candidate reader (reference implementation in Python): one photo in, the identifier out.

Needs numpy, Pillow and onnxruntime only (no OpenCV), and the models made by make_models.py.
Every step is plain array code so it ports to C++ (the Lambda build) and JavaScript (the browser
demo); extract/vin/PIPELINE.md describes each step.

    from reader import Reader
    r = Reader()                      # models from extract/vin/models (or VIN_MODELS)
    out = r.read(open('photo.jpg', 'rb').read())
    out['text'], out['status'], out['reason']

Steps:
 1. decode (Pillow; EXIF orientation applied; HEIC when pillow-heif is installed)
 2. detect text on a copy whose long side is det_side (DB detector, PP-OCR), boxes found with a
    run-length connected-component pass and a minimum-area rectangle (no OpenCV)
 3. cut each box from the FULL-resolution photo, straightened, 48 px high
 4. recognise (CTC); vertical boxes are read turned both ways and the better reading kept;
    an orientation classifier turns upside-down boxes
 5. choose the identifier with the rules in rules.py (labels, shape, check digit, status)
 6. extra passes only when needed: an unconfirmed VIN line is re-read from a wider, contrast-
    stretched cut; with no VIN located, a second detection on a local-contrast (CLAHE) copy
"""
import io
import math
import os
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

import rules

try:  # HEIC photos (6 inspection photos are HEIC named .jpeg)
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

HERE = Path(__file__).resolve().parent
DEFAULTS = dict(
    det='det_v6tiny', rec='rec_v6small', cls='',  # model tags (models/<tag>.onnx); cls '' = off
    det_side=768,          # long side of the detector's copy (multiple of 32 after rounding)
    det_upscale=True,      # also enlarge photos smaller than det_side (the earlier reader did)
    full_max=2000,         # long side of the full-resolution copy the boxes are cut from
    thresh=0.3, box_thresh=0.5, unclip=1.6, min_size=3, max_boxes=80,
    rec_h=48, rec_max_w=1600, rec_batch=8,
    vertical_both=True,    # read vertical boxes turned 90 and 270 degrees, keep the better
    strip_reread=True,     # second opinion on an unconfirmed VIN line
    clahe_pass=True,       # second detection on a CLAHE copy when no VIN line was located
    clahe_clip=3.0, clahe_tiles=8,
    threads=0,             # ONNX Runtime threads (0 = visible cores)
    **rules.OPTS,          # the rule switches (rules.py)
)


# ---------------------------------------------------------------- models

def session(path, threads):
    so = ort.SessionOptions()
    so.enable_cpu_mem_arena = False
    so.enable_mem_pattern = False
    so.intra_op_num_threads = threads or len(os.sched_getaffinity(0))
    so.inter_op_num_threads = 1
    so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    so.log_severity_level = 3
    return ort.InferenceSession(str(path), so, providers=['CPUExecutionProvider'])


def rec_classes(sess):
    meta = sess.get_modelmeta().custom_metadata_map
    chars = meta['character'].split('\n')
    return ['<blank>'] + chars + ([' '] if meta.get('use_space_char', 'true') == 'true' else [])


# ---------------------------------------------------------------- image helpers

def decode(raw, full_max):
    im = Image.open(io.BytesIO(raw))
    if im.format == 'JPEG' and max(im.size) >= 2 * full_max:
        im.draft('RGB', (full_max, full_max))          # JPEG: decode at 1/2, 1/4 or 1/8 scale
    im = ImageOps.exif_transpose(im)
    if im.mode != 'RGB':
        im = im.convert('RGB')
    if max(im.size) > full_max:
        s = full_max / max(im.size)
        im = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.BILINEAR)
    return im


def to_input(arr):
    """uint8 H x W x 3 RGB -> float32 1 x 3 x H x W, BGR (as PP-OCR was trained), scaled to [-1, 1]."""
    x = arr[:, :, ::-1].transpose(2, 0, 1).astype(np.float32)
    x *= 1 / 127.5
    x -= 1.0
    return x


def clahe(grey, clip=3.0, tiles=8):
    """Contrast-limited adaptive histogram equalisation of a uint8 image (as OpenCV's CLAHE):
    a clipped histogram per tile, and each pixel mapped by bilinear interpolation of the four
    nearest tiles' mappings."""
    h, w = grey.shape
    th, tw = math.ceil(h / tiles), math.ceil(w / tiles)
    pad = np.pad(grey, ((0, th * tiles - h), (0, tw * tiles - w)), mode='reflect')
    t = pad.reshape(tiles, th, tiles, tw).transpose(0, 2, 1, 3).reshape(tiles, tiles, -1)
    hist = np.stack([np.bincount(t[i, j], minlength=256) for i in range(tiles) for j in range(tiles)]).astype(np.float64)
    limit = max(1.0, clip * th * tw / 256)
    excess = np.maximum(hist - limit, 0).sum(1, keepdims=True)
    hist = np.minimum(hist, limit) + excess / 256
    lut = np.clip(np.round(np.cumsum(hist, 1) * 255 / (th * tw)), 0, 255).reshape(tiles, tiles, 256)
    yc = (np.arange(h) + 0.5) / th - 0.5
    xc = (np.arange(w) + 0.5) / tw - 0.5
    y0 = np.clip(np.floor(yc).astype(int), 0, tiles - 1)
    x0 = np.clip(np.floor(xc).astype(int), 0, tiles - 1)
    y1, x1 = np.minimum(y0 + 1, tiles - 1), np.minimum(x0 + 1, tiles - 1)
    fy = np.clip(yc - y0, 0, 1)[:, None]
    fx = np.clip(xc - x0, 0, 1)[None, :]
    g = grey.astype(np.intp)
    a = lut[y0[:, None], x0[None, :], g]
    b = lut[y0[:, None], x1[None, :], g]
    c = lut[y1[:, None], x0[None, :], g]
    d = lut[y1[:, None], x1[None, :], g]
    out = (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy
    return out.astype(np.uint8)


# ---------------------------------------------------------------- detection post-processing

def components(mask):
    """Connected components (8-connected) of a boolean map, by runs: returns (ys, x0s, x1s, label)
    per run, x1 exclusive."""
    h, w = mask.shape
    pad = np.zeros((h, w + 2), np.int8)
    pad[:, 1:-1] = mask
    d = np.diff(pad, axis=1)
    ys, xs = np.nonzero(d == 1)
    _, xe = np.nonzero(d == -1)
    n = len(ys)
    if n == 0:
        return ys, xs, xe, np.zeros(0, int)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    starts = np.searchsorted(ys, np.arange(h + 1)).tolist()
    xl, xr = xs.tolist(), xe.tolist()
    for y in range(h - 1):
        i, a1 = starts[y], starts[y + 1]
        j, b1 = a1, starts[y + 2]
        while i < a1 and j < b1:
            if xl[i] <= xr[j] and xl[j] <= xr[i]:      # touching, diagonals included
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[max(ri, rj)] = min(ri, rj)
            if xr[i] < xr[j]:
                i += 1
            else:
                j += 1
    lab = np.array([find(i) for i in range(n)])
    return ys, xs, xe, lab


def hull(points):
    """Convex hull (monotone chain) of an N x 2 array."""
    p = np.unique(points, axis=0)
    if len(p) < 3:
        return p.astype(float)
    p = p[np.lexsort((p[:, 1], p[:, 0]))].tolist()

    def half(pts):
        out = []
        for q in pts:
            while len(out) >= 2 and ((out[-1][0] - out[-2][0]) * (q[1] - out[-2][1])
                                     - (out[-1][1] - out[-2][1]) * (q[0] - out[-2][0])) <= 0:
                out.pop()
            out.append(q)
        return out
    lower, upper = half(p), half(p[::-1])
    return np.array(lower[:-1] + upper[:-1], float)


def min_area_rect(points):
    """(center, (long side, short side), unit vector along the long side) of the smallest rectangle."""
    h = hull(points)
    if len(h) < 3:
        lo, hi = points.min(0).astype(float), points.max(0).astype(float)
        h = np.array([lo, [hi[0], lo[1]], hi, [lo[0], hi[1]]])
    e = np.roll(h, -1, axis=0) - h
    ln = np.hypot(e[:, 0], e[:, 1])
    keep = ln > 1e-9
    u = e[keep] / ln[keep, None]
    v = np.stack([-u[:, 1], u[:, 0]], 1)
    pu, pv = h @ u.T, h @ v.T
    du, dv = pu.max(0) - pu.min(0), pv.max(0) - pv.min(0)
    k = int(np.argmin(du * dv))
    cu, cv = (pu[:, k].max() + pu[:, k].min()) / 2, (pv[:, k].max() + pv[:, k].min()) / 2
    center = cu * u[k] + cv * v[k]
    a, b, uu = du[k], dv[k], u[k]
    if b > a:                                     # long side first
        a, b, uu = b, a, v[k]
    if abs(uu[0]) >= abs(uu[1]):
        if uu[0] < 0:
            uu = -uu                              # horizontal-ish: along points right
    elif uu[1] < 0:
        uu = -uu                                  # vertical-ish: along points down
    return center, (a, b), uu


def db_boxes(prob, cfg):
    """Text boxes from the detector's probability map: [(corners 4 x 2 [tl, tr, br, bl], score)]."""
    mask = prob > cfg['thresh']
    m = mask.copy()                               # 2 x 2 dilation, as RapidOCR
    m[1:, :] |= mask[:-1, :]
    m[:, 1:] |= mask[:, :-1]
    m[1:, 1:] |= mask[:-1, :-1]
    ys, xs, xe, lab = components(m)
    if len(ys) == 0:
        return []
    uniq, inv = np.unique(lab, return_inverse=True)
    cs = np.zeros((prob.shape[0], prob.shape[1] + 1), np.float64)
    np.cumsum(prob, axis=1, out=cs[:, 1:])
    run_sum = cs[ys, xe] - cs[ys, xs]
    run_len = (xe - xs).astype(np.float64)
    tot = np.bincount(inv, weights=run_sum)
    cnt = np.bincount(inv, weights=run_len)
    order = np.argsort(inv, kind='stable')
    bounds_ = np.searchsorted(inv[order], np.arange(len(uniq) + 1))
    out = []
    for k in np.argsort(-cnt)[:1000]:
        if cnt[k] < 4:
            continue
        score = tot[k] / cnt[k]
        if score < cfg['box_thresh']:
            continue
        r = order[bounds_[k]:bounds_[k + 1]]
        pts = np.concatenate([np.stack([xs[r], ys[r]], 1), np.stack([xe[r], ys[r]], 1),
                              np.stack([xs[r], ys[r] + 1], 1), np.stack([xe[r], ys[r] + 1], 1)])
        center, (a, b), u = min_area_rect(pts)
        if b < cfg['min_size']:
            continue
        dist = a * b * cfg['unclip'] / (2 * (a + b))
        a, b = a + 2 * dist, b + 2 * dist
        if b < cfg['min_size'] + 2:
            continue
        if abs(u[1]) > abs(u[0]) and a < 1.5 * b:  # a squat box standing upright: read it level
            u, a, b = np.array([u[1], -u[0]]), b, a
            if u[0] < 0:
                u = -u
        v = np.array([-u[1], u[0]])
        if v[1] < 0 if abs(u[0]) >= abs(u[1]) else v[0] > 0:
            v = -v   # the text's "down": +y for a level box; -x for an upright one (text turned 90 cw)
        tl = center - u * a / 2 - v * b / 2
        out.append((np.array([tl, tl + u * a, tl + u * a + v * b, tl + v * b]), float(score)))
    return out


# ---------------------------------------------------------------- the reader

class Reader:
    def __init__(self, models=None, **cfg):
        self.cfg = {**DEFAULTS, **cfg}
        for k in rules.OPTS:
            rules.OPTS[k] = type(DEFAULTS[k])(self.cfg[k])
        md =Path(models or os.environ.get('VIN_MODELS') or HERE / 'models')
        t = self.cfg['threads']
        self.det = session(md / f"{self.cfg['det']}.onnx", t)
        self.rec = session(md / f"{self.cfg['rec']}.onnx", t)
        self.cls = session(md / f"{self.cfg['cls']}.onnx", t) if self.cfg['cls'] else None
        self.classes = rec_classes(self.rec)
        self.det_in = self.det.get_inputs()[0].name
        self.rec_in = self.rec.get_inputs()[0].name

    # -- detection
    def detect(self, im, enhance=False):
        c = self.cfg
        s = c['det_side'] / max(im.size)
        if s > 1 and not c['det_upscale']:
            s = 1.0
        w, h = max(32, round(im.width * s / 32) * 32), max(32, round(im.height * s / 32) * 32)
        small = im.resize((w, h), Image.BILINEAR)
        arr = np.asarray(small)
        if enhance:
            g = clahe(np.asarray(small.convert('L')), c['clahe_clip'], c['clahe_tiles'])
            arr = np.repeat(g[:, :, None], 3, 2)
        prob = self.det.run(None, {self.det_in: to_input(arr)[None]})[0][0, 0]
        fx, fy = im.width / w, im.height / h
        boxes = []
        for q, sc in db_boxes(prob, c):
            q = q * [fx, fy]
            q[:, 0] = q[:, 0].clip(0, im.width)
            q[:, 1] = q[:, 1].clip(0, im.height)
            boxes.append((q, sc))
        return boxes[:c['max_boxes']]

    # -- cutting a box out of the full-resolution photo
    def cut(self, im, quad, margin=0.0):
        """The box as a straight strip rec_h pixels high. quad: [start-top, end-top, end-bottom,
        start-bottom] in the text's reading frame; margin: extra height share added on each side."""
        tl, tr, br, bl = [np.asarray(p, float) for p in quad]
        if margin:
            along, down = tr - tl, bl - tl
            hh = np.hypot(*down)
            d = down / max(hh, 1e-6) * hh * margin
            a = along / max(np.hypot(*along), 1e-6) * hh * margin
            tl, tr, br, bl = tl - d - a, tr - d + a, br + d + a, bl + d - a
        bw = (np.hypot(*(tr - tl)) + np.hypot(*(br - bl))) / 2
        bh = (np.hypot(*(bl - tl)) + np.hypot(*(br - tr))) / 2
        H = self.cfg['rec_h']
        W = int(min(self.cfg['rec_max_w'], max(8, round(H * bw / max(bh, 1)))))
        data = (*tl, *bl, *br, *tr)
        if bh > 1.5 * H:                   # big text: cut at its own size, then shrink (anti-aliased)
            nat = im.transform((max(1, round(bw)), max(1, round(bh))), Image.QUAD, data, Image.BILINEAR)
            return nat.resize((W, H), Image.BILINEAR)
        return im.transform((W, H), Image.QUAD, data, Image.BILINEAR)

    # -- recognition
    def recognise(self, strips):
        """[(text, score, chars)] per strip; chars = [(char, prob, x as a share of the strip width)]."""
        out = [None] * len(strips)
        order = sorted(range(len(strips)), key=lambda i: strips[i].width)
        B = self.cfg['rec_batch']
        for g in range(0, len(order), B):
            idx = order[g:g + B]
            W = max(strips[i].width for i in idx)
            W = int(math.ceil(W / 8) * 8)
            x = np.zeros((len(idx), 3, self.cfg['rec_h'], W), np.float32)
            for k, i in enumerate(idx):
                a = to_input(np.asarray(strips[i]))
                x[k, :, :, :a.shape[2]] = a
            prob = self.rec.run(None, {self.rec_in: x})[0]
            T = prob.shape[1]
            best = prob.argmax(-1)
            bp = prob.max(-1)
            for k, i in enumerate(idx):
                chars, prev = [], 0
                frac = W / strips[i].width
                for t in range(T):
                    c = int(best[k, t])
                    if c != 0 and c != prev:
                        chars.append([self.classes[c], float(bp[k, t]), (t + 0.5) / T * frac])
                    elif c != 0 and c == prev:
                        chars[-1][1] = max(chars[-1][1], float(bp[k, t]))
                    prev = c
                text = ''.join(ch for ch, _, _ in chars)
                score = float(np.mean([p for _, p, _ in chars])) if chars else 0.0
                out[i] = (text, score, [tuple(ch) for ch in chars])
        return out

    def read_lines(self, im, boxes, contrast=False):
        """Read every box. An upright box (text turned 90 or 270 degrees) is read both ways and the
        better reading kept. Each line's box is stored in its reading frame; 'turn' is the clockwise
        turn that makes its text level (0, 90, 180, 270)."""
        c = self.cfg
        jobs = []
        for n, (q, _) in enumerate(boxes):
            flipped = q[[2, 3, 0, 1]]
            if abs(q[1][1] - q[0][1]) > abs(q[1][0] - q[0][0]):     # upright: text turned 90 cw or 270 cw
                jobs.append((n, q, 270))
                if c['vertical_both']:
                    jobs.append((n, flipped, 90))
            else:
                jobs.append((n, q, 0))
        strips = []
        for _, q, _ in jobs:
            s = self.cut(im, q)
            if contrast:
                s = ImageOps.autocontrast(s.convert('L'), cutoff=1).convert('RGB')
            strips.append(s)
        res = self.recognise(strips) if strips else []
        lines = {}
        for (n, q, t), (text, score, chars) in zip(jobs, res):
            if n not in lines or score * len(text) > lines[n][1] * len(lines[n][0]):
                lines[n] = (text, score, chars, q, t)
        out = []
        for text, score, chars, q, t in lines.values():
            if text.strip():
                out.append({'box': q.round(1).tolist(), 'text': text, 'score': score, 'chars': chars, 'turn': t})
        out.sort(key=lambda l: (rules.bounds(l['box'])[1], rules.bounds(l['box'])[0]))
        return out

    def strip_check(self, im, cand):
        """Second opinion on an unconfirmed 17-character VIN: its line cut wider and contrast-stretched."""
        q = np.array(cand['line']['box'], float)
        found = []
        for margin, contrast in ((0.15, False), (0.15, True)):
            s = self.cut(im, q, margin)
            if contrast:
                s = ImageOps.autocontrast(s.convert('L'), cutoff=1).convert('RGB')
            text, score, _ = self.recognise([s])[0]
            found = [(ident, score) for kind, ident, _, _ in rules.shaped_ids(text) if kind == 'vin']
            if found:
                break
        if not found:
            return
        valid = [f for f in found if rules.check_digit_ok(f[0]) and f[0][0] in rules.CHECK_DIGIT_REGIONS]
        same = [f for f in found if f[0] == cand['text']]
        if valid:
            cand['text'], cand['score'] = max(valid, key=lambda f: f[1])
            cand['raw'] = cand['text']
            cand['method'] += ', strip re-read'
            cand['status'], cand['reason'] = rules.judge(cand)
        elif same:
            cand['score'] = max(cand['score'], same[0][1])
            cand['method'] += ', strip agrees'
            cand['status'], cand['reason'] = rules.judge(cand)
        else:
            cand['other_reading'] = found[0][0]
            cand['status'] = 'review'
            cand['reason'] = f"two readings of the same line disagree: {cand['text']} and {found[0][0]}"

    # -- one photo
    def read(self, raw):
        t0 = time.perf_counter()
        c = self.cfg
        empty = {'text': '', 'vin': '', 'kind': '', 'confidence': 0.0, 'candidates': [], 'checksum_ok': None,
                 'orientation': 0, 'status': 'retake', 'reason': '', 'method': '', 'box': [], 'lines': []}
        try:
            im = decode(raw, c['full_max'])
        except Exception as ex:  # noqa: BLE001
            return {**empty, 'reason': f'photo could not be opened ({type(ex).__name__})', 'ms': 0}
        passes = [False] + ([True] if c['clahe_pass'] else [])
        best, best_cands, all_lines, any_text, located = None, [], [], False, False
        for enhance in passes:
            if enhance and (located or (best and best['status'] == 'ok')):
                break
            boxes = self.detect(im, enhance)
            lines = self.read_lines(im, boxes, contrast=enhance)
            all_lines += lines
            any_text = any_text or bool(lines)
            cand, cands = rules.choose(lines)
            if cand and cand['kind'] == 'vin' and len(cand['text']) == 17:
                located = True
                if cand['checksum_ok'] is False and c['strip_reread']:
                    self.strip_check(im, cand)
            if cand and (best is None or rules.rank(cand)[:-1] > rules.rank(best)[:-1]):
                if enhance:
                    cand['method'] += ', contrast boosted'
                best, best_cands = cand, cands
            if best and best['status'] == 'ok':
                break
        ms = (time.perf_counter() - t0) * 1000
        lines_out = [{'text': l['text'], 'score': round(l['score'], 4), 'box': l['box']} for l in all_lines]
        if best is None:
            return {**empty, 'reason': 'no identifier found in the text' if any_text else 'no text found',
                    'lines': lines_out, 'ms': ms}
        rules.repair(best)
        rules.final_status(best)
        others = [best['other_reading']] if best.get('other_reading') else []
        for cc in sorted(best_cands, key=rules.rank, reverse=True):
            if cc['text'] != best['text'] and cc['text'] not in others:
                others.append(cc['text'])
        turn = best['line'].get('turn', 0)
        return {'text': best['text'], 'vin': best['text'], 'kind': rules.OUT_KIND.get(best['kind'], 'other'),
                'confidence': round(best['score'], 4), 'candidates': others, 'checksum_ok': best['checksum_ok'],
                'orientation': turn, 'status': best['status'], 'reason': best['reason'], 'method': best['method'],
                'box': [[round(x, 1), round(y, 1)] for x, y in best['box']], 'lines': lines_out, 'ms': ms}
