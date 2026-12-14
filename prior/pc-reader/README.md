# The earlier reader (a baseline)

An earlier VIN / HIN / serial reader by the author, in Python with RapidOCR. It is the strongest
baseline, so the scoreboard requires it (engine `pc-reader` in the stand-in). The rules of the
new reader (`extract/vin/rules.py`, `extract/vin/rs/core/src/rules.rs`) started from it.

## What it does

`ocr_vin.py` reads one photo with RapidOCR and returns
`{vin, kind, confidence, candidates, checksum_ok, orientation, status, reason}`:

1. **Find the identifier** after a label ("VIN", "Frame No.", "HIN", "Hull ID", "Serial No.",
   "S/N", "Engine No.", "Chassis"), in the same line, the box to the right or the box below. Else
   by its shape (17-character VIN, 12-character HIN). Else the longest word with letters and
   digits (always `review`).
2. **Decide the status:** a valid check digit gives `ok`. A failing check digit on a North
   American or Chinese VIN gives `review`. Where no check digit is used, `ok` needs a VIN label
   and a high score. Two different valid VINs give `review`. Nothing usable gives `retake`.
3. **Second reads:** an unconfirmed VIN line is cut out, enlarged and read again. Without a VIN,
   the photo is read again with CLAHE. Text that runs up or down turns the photo by 90 degrees.

## Files

| File | What it is |
|---|---|
| `ocr_vin.py` | The reader: `python ocr_vin.py <photo or folder> [output folder]` |
| `lambda/` | The reader as a container Lambda: `docker build -t vin-ocr:pc-reader prior/pc-reader/lambda`. The event is `{"image_b64": ...}` (`tools/standin_bench.py --event pc-reader`). |
