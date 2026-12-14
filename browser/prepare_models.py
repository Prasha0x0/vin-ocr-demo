"""Copy RapidOCR's ONNX models into a folder for the browser engine, with their character lists.

The recognizer's character list sits in the ONNX file's metadata ("character"). onnxruntime-web
cannot read custom metadata, so it is written next to the model as <model>.dict.txt (one
character per line, without CTC's blank and the trailing space, exactly as RapidOCR reads it).

Usage (needs rapidocr, onnxruntime, and onnx for the second argument, the reader's models):
    uv run --python 3.12 --with rapidocr==3.10.1 --with onnxruntime==1.32.0 --with onnx \
      python browser/prepare_models.py demo/.build/models [extract/vin/models]

It writes:
    PP-OCRv6_det_small.onnx, PP-OCRv6_rec_small.onnx (+ .dict.txt)   RapidOCR 3.x defaults
    ch_PP-OCRv4_det_mobile.onnx, ch_PP-OCRv4_rec_mobile.onnx (+ .dict.txt)   the reference baseline models
    ch_ppocr_mobile_v2.0_cls_mobile.onnx                               text-line 0/180 classifier
    models.json   file sizes, SHA-256, inputs and outputs of each model
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

import onnxruntime as ort
import rapidocr
from rapidocr import RapidOCR

MODELS = Path(rapidocr.__file__).resolve().parent / 'models'


def describe(path):
    s = ort.InferenceSession(str(path), providers=['CPUExecutionProvider'])
    meta = s.get_modelmeta().custom_metadata_map
    return s, {'file': path.name, 'bytes': path.stat().st_size,
               'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
               'inputs': [[i.name, i.shape, i.type] for i in s.get_inputs()],
               'outputs': [[o.name, o.shape, o.type] for o in s.get_outputs()],
               'metadata_keys': sorted(meta)}


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else 'demo/models')
    out.mkdir(parents=True, exist_ok=True)
    # Make RapidOCR fetch the PP-OCRv4 mobile models into its models folder (once).
    v4 = {'Det.ocr_version': rapidocr.OCRVersion('PP-OCRv4'), 'Det.model_type': rapidocr.ModelType('mobile'),
          'Rec.ocr_version': rapidocr.OCRVersion('PP-OCRv4'), 'Rec.model_type': rapidocr.ModelType('mobile')}
    eng = RapidOCR(params=v4)
    eng._load_det_model()
    eng._load_rec_model()
    RapidOCR()._load_cls_model()
    info = []
    for p in sorted(MODELS.glob('*.onnx')):
        s, d = describe(p)
        shutil.copy2(p, out / p.name)
        meta = s.get_modelmeta().custom_metadata_map
        if 'character' in meta:
            chars = meta['character'].splitlines()
            (out / (p.name + '.dict.txt')).write_text('\n'.join(chars), encoding='utf-8')
            d['characters'] = len(chars)
        info.append(d)
        print(json.dumps(d))
    # The candidate reader's models (extract/vin/make_models.py output), with its class list as
    # reader.rec_classes() builds it (blank first; space last when use_space_char is true)
    cand = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    if cand:
        import onnx
        # det_v6tiny + rec_v6small: the JavaScript candidate; all four: the Rust core (extract/vin/rs)
        for tag in ('det_v6tiny', 'det_v6small', 'rec_v6small', 'rec_v6tiny'):
            p = cand / f'{tag}.onnx'
            if not p.exists():
                continue
            if (cand / f'{tag}.chars').exists():  # the Rust core's class list (make_models.py)
                shutil.copy2(cand / f'{tag}.chars', out / f'{tag}.chars')
            s, d = describe(p)
            # The slim recogniser keeps the source's declared shapes (18,710 classes), which
            # onnxruntime-web's shape check refuses: drop the stale intermediate shapes and declare
            # the output's last dimension as the number of classes kept.
            m = onnx.load(str(p))
            n_out = s.get_outputs()[0].shape[-1]
            if tag.startswith('rec'):
                del m.graph.value_info[:]
                dim = m.graph.output[0].type.tensor_type.shape.dim[-1]
                meta = s.get_modelmeta().custom_metadata_map
                dim.dim_value = 1 + len(meta['character'].split('\n')) + (1 if meta.get('use_space_char', 'true') == 'true' else 0)
            onnx.save(m, str(out / p.name))
            d['declared_classes'] = n_out
            meta = s.get_modelmeta().custom_metadata_map
            if 'character' in meta:
                classes = ['<blank>'] + meta['character'].split('\n') + ([' '] if meta.get('use_space_char', 'true') == 'true' else [])
                (out / f'{tag}.classes.json').write_text(json.dumps(classes), encoding='utf-8')
                d['classes'] = len(classes)
            info.append(d)
            print(json.dumps(d))
    (out / 'models.json').write_text(json.dumps(info, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()
