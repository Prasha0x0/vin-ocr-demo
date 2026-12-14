# Measurements

| Folder | What it is |
|---|---|
| `runs/<run id>/` | Every measured run: `run.json` (what ran, where, with which limits) and `results.jsonl` (one line for each call). `tools/runlib.py` documents the format. The scoreboard reads only this folder. |
| `labels/truth.csv` | The label of each photo: `file,text,kind,confidence,checked_by,note` |
| `labels/split.csv` | The frozen split: `file,group,split` (`dev` or `test`) |

## Run ids

| Run id | What it is |
|---|---|
| `standin-fc-cand-<image>-<MemorySize>` | The reader (role `candidate`) as a container Lambda in the stand-in (fakecloud with Lambda's CPU share). `<image>` is the hash of the engine's sources. |
| `standin-fc-<engine>-<MemorySize>` | A baseline engine as a container Lambda in the stand-in: `rapid` (RapidOCR, default models), `rapid-v4` (RapidOCR, PP-OCRv4 models), `paddle`, `doctr`, `easyocr`, `tesseract`, `pc-reader` (the earlier reader). Sizes: the smallest MemorySize that works, 2,048, 3,008 and 4,096 MB. |
| `bench-api-default` | An existing HTTP OCR service (anonymised), called over HTTPS with its default settings |
| `browser-*` | The engines in a browser (headless Chromium or Firefox), role `historical` |
| `userpc-*`, `synth-*`, `seed-web-*` | Earlier runs on other photo sets or machines, role `historical` (shown in the table, never used as a baseline) |

## Rules

- A run is never changed after it is finished. A new measurement gets a new run id.
- Each run records its machine as a hash, never as a name.
- **Redaction:** the inspection photos are customer data. In each run, an inspection photo has an
  opaque id (`inspection/insp_<hash>.jpg`). The texts read from it, the candidates and the reason
  are removed. `text`, `best_vin`, `vin` and `vins` hold stand-in values that give the same
  scoreboard result against `labels/truth.csv`. Times, memory, status, kind and check-digit flags
  are kept. Each redacted row has `"redacted": true`.
