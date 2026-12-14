#!/usr/bin/env python3
"""Build the augmented test set (the specification's phase 5) and the image-size set (phase 6 item 3).

  python tools/make_augmented.py                         # data/vin/augmented/ + augmented.csv
  python tools/make_augmented.py --workers 4 --dev-per-source 20
  python tools/make_augmented.py --sizes data/vin/sizes  # dev photos at 640/1280/1600/2000/full

Augmented set (deterministic, seed 13):
  - Sources: every labelled TEST photo of data/vin/split.csv, plus a seeded sample of DEV photos
    (--dev-per-source per source set, inspection and web). The same photos get every transform, so
    the strengths of one transform compare on the same photos. Augmentations of test photos are for
    reporting only, never for tuning.
  - Each source is first made as the bench page sends it (upright, long side <= 1600 px, JPEG 88:
    extract/vin/evaluate.upload_bytes); the transform works on that image. The result is saved as
    JPEG quality 92 (the jpeg transform: its own quality).
  - Output: data/vin/augmented/<source stem>__<transform>_<strength>.jpg and augmented.csv with
    augmented_file,source_file,transform,params (params: JSON with the strength and the seeded
    choices) plus split,source_set (the truth is the source photo's). The sampling is written to
    data/vin/augmented/sampling.json.
  - Transform "none" is the unchanged upload (the reference row of every curve).

Image-size set: every labelled DEV photo, sent at long side 640, 1280, 1600 (the bench default),
2000 and full (the original; HEIC, PNG and EXIF-turned photos re-encoded as upright JPEG 95, the
others as is), into <dir>/<size>/<photo>. Smaller photos are not enlarged.

Pillow and numpy only. Every random choice comes from a generator seeded by (seed, photo, transform,
strength), so one photo's result does not depend on the others or on the worker count.
"""
import argparse
import csv
import hashlib
import io
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'extract/vin'))
import evaluate as ev  # noqa: E402  (truth, split, photo search and the bench upload)

SEED = 13
SAVE_Q = 92

# transform -> strengths (one image per strength)
TRANSFORMS = {
    'none': [0],
    'rotate': [90, 180, 270],                        # degrees counter-clockwise
    'tilt': [-15, -10, -5, 5, 10, 15],               # degrees, canvas grows
    'perspective': [0.05, 0.1, 0.15, 0.2],           # one edge shrunk by this fraction at each end
    'brightness': [0.4, 0.6, 1.5, 2.0],              # pixel factor
    'contrast': [0.3, 0.5, 0.7],                     # factor around the mean
    'gamma': [0.4, 0.6, 1.6, 2.5],                   # out = in ** gamma
    'shadow': [0.3, 0.5, 0.7],                       # darkening inside a soft band
    'gradient': [0.3, 0.5, 0.7],                     # darkening at the dark end of a linear ramp
    'glare': [0.05, 0.1, 0.15],                      # spot radius / short side, on the text area
    'grayscale': [1],
    'channel_shuffle': [1, 2],                       # 1: RGB->BGR, 2: RGB->GBR
    'invert': [1],
    'hue_shift': [60, 120, 180],                     # degrees
    'colour_cast': [0.15, 0.3, 0.45],                # channel gain change
    'motion_blur': [0.005, 0.01, 0.02],              # kernel length / long side
    'gaussian_blur': [1.5, 3.0, 5.0],                # sigma in px at a 1600 px long side
    'noise': [10, 20, 35],                           # Gaussian sigma (0-255)
    'jpeg': [20, 40, 60, 90],                        # JPEG quality
    'downscale': [640, 1280],                        # long side in px
    'occlusion': [0.1, 0.2, 0.3],                    # strip width / text-area width
}
SIZES = ['640', '1280', '1600', '2000', 'full']


def rng_for(*key):
    h = hashlib.sha256(repr((SEED,) + key).encode()).digest()
    return np.random.default_rng(int.from_bytes(h[:8], 'little'))


def arr(im):
    return np.asarray(im, dtype=np.float32)


def img(a):
    return Image.fromarray(np.clip(np.rint(a), 0, 255).astype(np.uint8), 'RGB')


def text_area(im):
    """Truth-free guess of the text area (x0, y0, x1, y1).

    Fine detail = |gray - blurred gray| at a 600 px long side; its top 5% pixels, box-blurred, give a
    density map. The area is the bounding box of the region around the densest point where the
    density is at least 40% of that maximum (printed text is dense fine detail; smooth reflections
    and large edges are not)."""
    g = im.convert('L')
    s = min(1.0, 600 / max(g.size))
    g = g.resize((max(8, round(g.width * s)), max(8, round(g.height * s))), Image.Resampling.BILINEAR)
    a = np.asarray(g, dtype=np.float32)
    e = np.abs(a - np.asarray(g.filter(ImageFilter.GaussianBlur(1.5)), dtype=np.float32))
    m = Image.fromarray(((e > np.percentile(e, 95)) * 255).astype(np.uint8))
    d = np.asarray(m.filter(ImageFilter.BoxBlur(max(2, round(0.03 * max(g.size))))), dtype=np.float32).copy()
    bh, bw = max(1, round(0.03 * d.shape[0])), max(1, round(0.03 * d.shape[1]))
    d[:bh, :] = 0; d[-bh:, :] = 0; d[:, :bw] = 0; d[:, -bw:] = 0   # no seed on the photo's border
    if d.max() <= 0:
        return 0, 0, im.width, im.height
    mask = d >= 0.25 * d.max()
    reg = np.zeros_like(mask)
    reg[np.unravel_index(int(np.argmax(d)), d.shape)] = True
    while True:                                       # grow the region inside the mask (8-connected)
        n = reg.copy()
        n[1:, :] |= reg[:-1, :]; n[:-1, :] |= reg[1:, :]; n[:, 1:] |= reg[:, :-1]; n[:, :-1] |= reg[:, 1:]
        n[1:, 1:] |= reg[:-1, :-1]; n[:-1, :-1] |= reg[1:, 1:]; n[1:, :-1] |= reg[:-1, 1:]; n[:-1, 1:] |= reg[1:, :-1]
        n &= mask
        if n.sum() == reg.sum():
            break
        reg = n
    ys, xs = np.nonzero(reg)
    k = 1 / s
    return int(xs.min() * k), int(ys.min() * k), max(int(xs.min() * k) + 2, int((xs.max() + 1) * k)), max(int(ys.min() * k) + 2, int((ys.max() + 1) * k))


def perspective_coeffs(dst, src):
    """Pillow PERSPECTIVE coefficients that map output points dst to input points src."""
    m, b = [], []
    for (x, y), (u, v) in zip(dst, src):
        m.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
        m.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    return np.linalg.solve(np.array(m, float), np.array(b, float)).tolist()


def apply(im, t, s, rng):
    """Return (image, extra params) for transform t at strength s."""
    w, h = im.size
    mean = tuple(int(c) for c in arr(im).reshape(-1, 3).mean(0))
    if t in ('none', 'jpeg'):                         # jpeg: the quality is applied when saving
        return im, {}
    if t == 'rotate':
        return im.transpose({90: Image.Transpose.ROTATE_90, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_270}[s]), {}
    if t == 'tilt':
        return im.rotate(s, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=mean), {}
    if t == 'perspective':
        side = ['top', 'bottom', 'left', 'right'][int(rng.integers(4))]
        d = s * (w if side in ('top', 'bottom') else h)
        c = {'top': [(d, 0), (w - d, 0), (w, h), (0, h)], 'bottom': [(0, 0), (w, 0), (w - d, h), (d, h)],
             'left': [(0, d), (w, 0), (w, h), (0, h - d)], 'right': [(0, 0), (w, d), (w, h - d), (0, h)]}[side]
        coeffs = perspective_coeffs(c, [(0, 0), (w, 0), (w, h), (0, h)])
        return im.transform((w, h), Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC, fillcolor=mean), {'side': side}
    a = arr(im)
    if t == 'brightness':
        return img(a * s), {}
    if t == 'contrast':
        m = a.mean()
        return img((a - m) * s + m), {}
    if t == 'gamma':
        return img(255 * (a / 255) ** s), {}
    if t in ('shadow', 'gradient'):
        ang = float(rng.uniform(0, np.pi))
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        proj = (xx - w / 2) * np.cos(ang) + (yy - h / 2) * np.sin(ang)
        half = 0.5 * abs(w * np.cos(ang)) + 0.5 * abs(h * np.sin(ang))
        if t == 'gradient':
            f = 1 - s * (proj + half) / (2 * half)                     # 1 at one end, 1 - s at the other
            extra = {'angle_deg': round(np.degrees(ang), 1)}
        else:
            width = float(rng.uniform(0.25, 0.4)) * 2 * half
            centre = float(rng.uniform(-0.3, 0.3)) * 2 * half
            edge = 0.1 * width
            inside = np.clip((width / 2 - np.abs(proj - centre)) / edge + 0.5, 0, 1)
            f = 1 - s * inside
            extra = {'angle_deg': round(np.degrees(ang), 1), 'band_width': round(width / (2 * half), 3), 'centre': round(centre / (2 * half), 3)}
        return img(a * f[..., None]), extra
    if t == 'glare':
        x0, y0, x1, y1 = text_area(im)
        cx, cy = float(rng.uniform(x0, x1)), float(rng.uniform(y0, y1))
        r = s * min(w, h)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        k = 0.97 * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * (r / 2) ** 2))
        return img(a + (255 - a) * k[..., None]), {'cx': round(cx / w, 3), 'cy': round(cy / h, 3)}
    if t == 'grayscale':
        return im.convert('L').convert('RGB'), {}
    if t == 'channel_shuffle':
        return img(a[..., [2, 1, 0] if s == 1 else [1, 2, 0]]), {'order': 'BGR' if s == 1 else 'GBR'}
    if t == 'invert':
        return img(255 - a), {}
    if t == 'hue_shift':
        hsv = np.asarray(im.convert('HSV')).copy()
        hsv[..., 0] = (hsv[..., 0].astype(np.int32) + round(s / 360 * 256)) % 256
        return Image.fromarray(hsv, 'HSV').convert('RGB'), {}
    if t == 'colour_cast':
        name = ['warm', 'cool', 'green'][int(rng.integers(3))]
        g = {'warm': (1, 0, -1), 'cool': (-1, 0, 1), 'green': (-0.5, 1, -0.5)}[name]
        return img(a * (1 + s * np.array(g, np.float32))), {'cast': name}
    if t == 'motion_blur':
        L = max(2, round(s * max(w, h)))
        ang = float(rng.uniform(0, np.pi))
        pad = L
        p = np.pad(a, ((pad, pad), (pad, pad), (0, 0)), mode='edge')
        acc = np.zeros_like(a)
        for i in range(L):
            o = i - (L - 1) / 2
            dx, dy = round(o * np.cos(ang)), round(o * np.sin(ang))
            acc += p[pad + dy:pad + dy + h, pad + dx:pad + dx + w]
        return img(acc / L), {'length_px': L, 'angle_deg': round(np.degrees(ang), 1)}
    if t == 'gaussian_blur':
        r = s * max(w, h) / 1600
        return im.filter(ImageFilter.GaussianBlur(r)), {'sigma_px': round(r, 2)}
    if t == 'noise':
        return img(a + rng.normal(0, s, a.shape).astype(np.float32)), {}
    if t == 'downscale':
        k = min(1.0, s / max(w, h))
        return im.resize((round(w * k), round(h * k)), Image.Resampling.LANCZOS), {'size': [round(w * k), round(h * k)]}
    if t == 'occlusion':
        # a grey strip across the text area's long side (the text's reading direction is taken as the
        # area's longer side), covering the fraction s of it, at a seeded position inside the area
        x0, y0, x1, y1 = text_area(im)
        b = a.copy()
        if (y1 - y0) > 1.3 * (x1 - x0):               # upright text: a horizontal strip
            sw = max(1, round(s * (y1 - y0)))
            sy = int(rng.integers(y0, max(y0 + 1, y1 - sw + 1)))
            b[sy:sy + sw, x0:x1] = 128
            return img(b), {'text_area': [x0, y0, x1, y1], 'strip_y': [sy, sy + sw]}
        sw = max(1, round(s * (x1 - x0)))
        sx = int(rng.integers(x0, max(x0 + 1, x1 - sw + 1)))
        b[y0:y1, sx:sx + sw] = 128
        return img(b), {'text_area': [x0, y0, x1, y1], 'strip_x': [sx, sx + sw]}
    raise ValueError(t)


def stem(f):
    return f.rsplit('.', 1)[0]


def make_one(job):
    f, path, out_dir = job
    up = Image.open(io.BytesIO(ev.upload_bytes(Path(path).read_bytes())))
    up = ImageOps.exif_transpose(up).convert('RGB')
    rows = []
    for t, strengths in TRANSFORMS.items():
        for s in strengths:
            name = f'{stem(f)}__{t}_{s}.jpg'
            im, extra = apply(up, t, s, rng_for(f, t, s))
            q = s if t == 'jpeg' else SAVE_Q
            im.save(Path(out_dir) / name, 'JPEG', quality=q)
            rows.append({'augmented_file': name, 'source_file': f, 'transform': t,
                         'params': json.dumps({'strength': s, **extra}, separators=(',', ':'))})
    return rows


def size_one(job):
    f, path, out_dir = job
    raw = Path(path).read_bytes()
    for size in SIZES:
        d = Path(out_dir) / size
        d.mkdir(parents=True, exist_ok=True)
        if size == 'full':
            im = Image.open(io.BytesIO(raw))
            turned = (im.getexif().get(0x0112, 1) or 1) != 1
            if im.format == 'JPEG' and not turned:
                data = raw
            else:
                b = io.BytesIO()
                ImageOps.exif_transpose(im).convert('RGB').save(b, 'JPEG', quality=95)
                data = b.getvalue()
        else:
            data = ev.upload_bytes(raw, side=int(size))
            if data is raw:                           # already small enough: still send it upright as JPEG
                im = Image.open(io.BytesIO(raw))
                if im.format != 'JPEG' or (im.getexif().get(0x0112, 1) or 1) != 1:
                    b = io.BytesIO()
                    ImageOps.exif_transpose(im).convert('RGB').save(b, 'JPEG', quality=88)
                    data = b.getvalue()
        (d / f).write_bytes(data)
    return f


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', default=str(ROOT / 'data/vin/augmented'))
    ap.add_argument('--dev-per-source', type=int, default=20, help='dev photos sampled per source set (inspection, web)')
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--sizes', metavar='DIR', help='only write the image-size set of the dev photos into DIR')
    a = ap.parse_args()
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass

    truth, split = ev.load_truth()
    photos = ev.find_photos()
    labelled = sorted(f for f in truth if f in photos)
    dev = [f for f in labelled if split.get(f) == 'dev']
    if a.sizes:
        with ProcessPoolExecutor(a.workers) as ex:
            n = sum(1 for _ in ex.map(size_one, [(f, str(photos[f]), a.sizes) for f in dev], chunksize=4))
        print(f'{n} dev photos x {len(SIZES)} sizes written to {a.sizes}')
        return

    test = [f for f in labelled if split.get(f) == 'test']
    rng = rng_for('dev-sample')
    dev_sample = []
    for src in ('inspection', 'web'):
        pool = sorted(f for f in dev if ev.source_of(photos[f]) == src)
        k = min(a.dev_per_source, len(pool))
        dev_sample += sorted(pool[i] for i in rng.choice(len(pool), k, replace=False))
    sources = test + dev_sample
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    with ProcessPoolExecutor(a.workers) as ex:
        for i, r in enumerate(ex.map(make_one, [(f, str(photos[f]), str(out)) for f in sources], chunksize=2), 1):
            rows += r
            if i % 20 == 0:
                print(f'{i}/{len(sources)} photos', flush=True)
    for r in rows:
        f = r['source_file']
        r['split'] = split.get(f, '')
        r['source_set'] = ev.source_of(photos[f])
    with open(out / 'augmented.csv', 'w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=['augmented_file', 'source_file', 'transform', 'params', 'split', 'source_set'])
        w.writeheader()
        w.writerows(rows)
    count = lambda fs, s: sum(ev.source_of(photos[f]) == s for f in fs)  # noqa: E731
    sampling = {'seed': SEED, 'transforms': TRANSFORMS, 'variants_per_photo': sum(len(v) for v in TRANSFORMS.values()),
                'test': {'photos': len(test), 'inspection': count(test, 'inspection'), 'web': count(test, 'web'), 'rule': 'every labelled test photo'},
                'dev': {'photos': len(dev_sample), 'inspection': count(dev_sample, 'inspection'), 'web': count(dev_sample, 'web'),
                        'rule': f'{a.dev_per_source} per source set, seeded sample (seed {SEED}) of {len(dev)} labelled dev photos'},
                'dev_files': dev_sample, 'images': len(rows)}
    (out / 'sampling.json').write_text(json.dumps(sampling, indent=1))
    print(f'{len(rows)} images from {len(sources)} photos ({len(test)} test, {len(dev_sample)} dev) in {out}')


if __name__ == '__main__':
    main()
