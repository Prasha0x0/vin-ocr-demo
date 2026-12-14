#!/usr/bin/env python3
"""Fetch the PP-OCR ONNX models the reader uses and make its slim recognisers.

  python extract/vin/make_models.py [--out extract/vin/models]

1. Downloads each source model once (RapidOCR's ModelScope mirror, pinned by SHA-256) into
   <out>/src/.
2. Copies the detectors as they are.
3. Cuts each recogniser's output layer down to the characters an identifier plate can show
   (KEEP below): the last MatMul + Add before the Softmax keeps only those columns, so the
   Softmax spreads over them alone. PP-OCRv6 small has 18,710 output classes (120 x 18,710 weights,
   9 MB, and a 18,710-wide output per time step); the slim one has 71. The character list is
   stored in the model's "character" metadata, as in the source models (index 0 = CTC blank).

The output names are fixed: det_<tag>.onnx, rec_<tag>.onnx. Needs numpy and onnx (build time only).
"""
import argparse
import hashlib
import urllib.request
from pathlib import Path

import numpy as np
import onnx
from onnx import numpy_helper

BASE = 'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/'
SOURCES = {  # tag: (path under BASE, sha256)
    'det_v6tiny': ('PP-OCRv6/det/PP-OCRv6_det_tiny.onnx', None),
    'det_v6small': ('PP-OCRv6/det/PP-OCRv6_det_small.onnx', None),
    'det_v4mobile': ('PP-OCRv4/det/ch_PP-OCRv4_det_mobile.onnx', None),
    'rec_v6tiny': ('PP-OCRv6/rec/PP-OCRv6_rec_tiny.onnx', None),
    'rec_v6small': ('PP-OCRv6/rec/PP-OCRv6_rec_small.onnx', None),
    'rec_v5en': ('PP-OCRv5/rec/en_PP-OCRv5_rec_mobile.onnx', None),
    'rec_v4mobile': ('PP-OCRv4/rec/ch_PP-OCRv4_rec_mobile.onnx', None),   # the reference baseline reader's recogniser
    'rec_v4en': ('PP-OCRv4/rec/en_PP-OCRv4_rec_mobile.onnx', None),
}
SHA = Path(__file__).with_name('models.sha256')   # "<sha256>  <tag>" lines, written on first fetch
KEEP = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-/.:#() '


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def fetch(tag, out):
    path, _ = SOURCES[tag]
    dst = out / 'src' / Path(path).name
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(BASE + path, dst)
    pins = dict(line.split()[::-1] for line in SHA.read_text().splitlines() if line.strip()) if SHA.exists() else {}
    got = sha256(dst)
    if tag in pins and pins[tag] != got:
        raise SystemExit(f'{dst}: SHA-256 {got} differs from the pinned {pins[tag]}')
    if tag not in pins:
        with open(SHA, 'a') as f:
            f.write(f'{got}  {tag}\n')
    return dst


def slim_rec(src, dst, keep=KEEP):
    m = onnx.load(src)
    g = m.graph
    meta = {p.key: p.value for p in m.metadata_props}
    chars = meta['character'].split('\n')
    classes = ['<blank>'] + chars + [' ']             # PP-OCR: blank first, space last
    # some exports (PP-OCRv4) keep weights in Constant nodes: make those initializers first
    for n in [n for n in g.node if n.op_type == 'Constant' and len(n.output) == 1]:
        t = next((a.t for a in n.attribute if a.name == 'value'), None)
        if t is not None and t.dims:
            t.name = n.output[0]
            g.initializer.append(t)
            g.node.remove(n)
    init = {i.name: i for i in g.initializer}
    soft = [n for n in g.node if n.op_type == 'Softmax'][-1]
    # walk back from the Softmax through Identity to the Add (bias) and MatMul (weights)
    prod = {o: n for n in g.node for o in n.output}
    n = prod[soft.input[0]]
    while n.op_type == 'Identity':
        n = prod[n.input[0]]
    add = n
    mm = prod[[i for i in add.input if i not in init][0]]
    w_name = [i for i in mm.input if i in init][0]
    b_name = [i for i in add.input if i in init][0]
    w, b = numpy_helper.to_array(init[w_name]), numpy_helper.to_array(init[b_name])
    if len(classes) == w.shape[1] + 1:               # a model without the space class
        classes = classes[:-1]
    assert w.shape[1] == len(classes) == b.shape[0], (w.shape, len(classes))
    idx = [0] + [classes.index(c) for c in keep if c in classes]
    kept = [classes[i] for i in idx[1:]]
    init[w_name].CopyFrom(numpy_helper.from_array(np.ascontiguousarray(w[:, idx]), w_name))
    init[b_name].CopyFrom(numpy_helper.from_array(np.ascontiguousarray(b[idx]), b_name))
    del g.value_info[:]     # stale shape annotations (18,710 classes); ONNX Runtime infers them again
    out = g.output[0]
    dims = out.type.tensor_type.shape.dim
    dims[-1].Clear()
    dims[-1].dim_value = len(idx)
    for p in m.metadata_props:
        if p.key == 'character':
            p.value = '\n'.join(c for c in kept if c != ' ')
    meta_space = [p for p in m.metadata_props if p.key == 'use_space_char']
    if not meta_space:
        m.metadata_props.add(key='use_space_char', value='true' if ' ' in kept else 'false')
    onnx.checker.check_model(m)
    onnx.save(m, dst)
    return len(classes), len(idx)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--out', default=str(Path(__file__).with_name('models')))
    ap.add_argument('--tags', nargs='*', default=list(SOURCES))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for tag in a.tags:
        if tag.endswith('_q8'):   # int8 weights (dynamic quantisation) of a model made above
            from onnxruntime.quantization import QuantType, quantize_dynamic
            src, dst = out / f'{tag[:-3]}.onnx', out / f'{tag}.onnx'
            quantize_dynamic(str(src), str(dst), weight_type=QuantType.QInt8, op_types_to_quantize=['MatMul', 'Gemm'])
            print(f'{tag}: {src.stat().st_size / 1e6:.1f} -> {dst.stat().st_size / 1e6:.1f} MB (int8 MatMul weights)')
            continue
        src = fetch(tag, out)
        dst = out / f'{tag}.onnx'
        if tag.startswith('rec_'):
            before, after = slim_rec(src, dst)
            # the class list beside the model, one per line in output order (line 1 = the CTC
            # blank, written as <blank>; a space class is written as <space>), for readers that do
            # not parse ONNX metadata (the Rust and browser readers)
            meta = {p.key: p.value for p in onnx.load(dst).metadata_props}
            classes = ['<blank>'] + meta['character'].split('\n') + (['<space>'] if meta.get('use_space_char') == 'true' else [])
            dst.with_suffix('.chars').write_text('\n'.join(classes) + '\n', encoding='utf-8')
            print(f'{tag}: {before} -> {after} classes, {src.stat().st_size / 1e6:.1f} -> {dst.stat().st_size / 1e6:.1f} MB')
        else:
            dst.write_bytes(src.read_bytes())
            print(f'{tag}: {dst.stat().st_size / 1e6:.1f} MB')


if __name__ == '__main__':
    main()
