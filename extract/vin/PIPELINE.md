# The candidate reader: pipeline steps

This page describes each step exactly. The engine is the Rust workspace `rs/` (`rs/core`: the
steps; `rs/cli`: the Lambda custom runtime and the dev commands; `rs/wasm`: the same core for the
browser, with onnxruntime-web doing the inference from JavaScript, so the browser's answers follow
the same code as the Lambda's). `cpp/vinread.cpp` is the frozen C++ version of the
same steps (same answers on 354 of 363 dev photos; the JPEG decoders differ in the last bit).
`reader.py` + `rules.py` are an older Python reference: they lack the cascade, the detector bands,
the batch limits, the second detector, the strip end padding and the HIN country code rule.

Settings: `VIN_<NAME>` environment variables (`rs/core/src/cfg.rs`; the defaults below are the
kept ones). No operator setting is needed: the work limits follow the Lambda MemorySize
(`AWS_LAMBDA_FUNCTION_MEMORY_SIZE`) by themselves:

| MemorySize | Tier | Work limits and extra work | ONNX Runtime | Workers |
|---|---|---|---|---|
| below 256 MB (128, 192) | lite | second pass only after a first pass of at most 5,000 strip columns, and not when a labelled identifier was found; at most 30 boxes per pass; the large recogniser re-reads at most 1,500 columns (identifier-like lines first); work guard (below) for a 29 s limit | minimal library, ORT-format models (memory) | 1 |
| 256-511 MB | lite | as above; work guard for a 5 s limit (also from 512 MB up, where it rarely binds) | release library, .onnx models | 1 |
| 512-1,023 MB | lite | as above, plus the retry (step 8) when the guard allows it: at 1,280 px, or at 960 px when only that fits (`retry_fallback`) | release | 1 |
| 1,024-1,768 MB | mid | second pass only after a first pass of at most 10,000 columns; at most 60 boxes per pass; retry at 1,280 px (with its own second pass) | release | 1 |
| 1,769-2,653 MB | full | no pass, box or column limits (the work guard for a 5 s limit stays); retry at 1,280 px (without its own second pass and zoom); zoom for no answer or a last-resort word (step 8) | release | 1 |
| 2,654 MB and above | top | as full | release | 2 from 2,654 MB (3,008 and 4,096 MB: 2) |

Without a MemorySize (dev runs, the browser) the full tier runs, with the visible cores as workers
and no work guard. Every tier reads label-like lines again with the large recogniser
(`label_reread`).

- **Workers** follow Lambda's CPU quota (MemorySize / 1,769 CPUs), not the visible cores:
  `floor(MemorySize / 1769 + 0.5)`, at most the visible cores and 4 (`worker_round`,
  `max_workers`; `VIN_THREADS` sets it). Each worker is an ONNX Runtime session with one thread.
  The detector bands and the recogniser batches of a step are independent jobs; the workers take
  them from a shared counter, and the strips are cut on as many threads. Only the first detector
  gets a session per worker (`par_models` `det`: each session holds its own weights; the
  detector is 60% of the CPU, and rec tiny in parallel gained no time). The answers do not depend
  on the number of workers. Two detector bands at once hold about 30-40 MB more.
- **Memory:** the Lambda image preloads jemalloc (`LD_PRELOAD`, `MALLOC_CONF=narenas:1,tcache:false`);
  glibc 2.34 kept the freed buffers of ONNX Runtime's runs (peak 160 against 125 MB on the same
  photos). Recogniser batches of at most 1,024 columns (`rec_cols_max`).
- **Work guard** (`work_max`, from the MemorySize when not set): the work of a photo is counted
  in units of one pixel of the first detector's input; a pixel of det2 counts 7.35, a strip column
  of the large recogniser 296, of the fast one 64 (`work_w`, fitted to the timing host's CPU times at 256 MB,
  `docs/RESULTS.md`). The limit is (time limit x MemorySize / 1,769 x 0.65 - 100 ms) / 2.727e-4 ms
  (`work_frac`, `work_margin_ms`: the fit missed one dev photo by 1.65 times on the timing host), with
  the time limit 5 s from 256 MB and 29 s below (and 1.3 times the CPU for the minimal library).
  Before an optional step the reader adds the step's estimated work: the second pass (det2's
  input pixels plus the first pass's reading; when that does not fit but the same pass with the
  first detector does, the first detector runs it), the read of the photo turned upright after an
  answer was found, the retry and the zoom. Counts only: the same photo always gets the same work
  and the same answer.

## Models (`make_models.py`)

| Tag | Source | Use |
|---|---|---|
| `det_v6tiny` | PP-OCRv6 tiny detector (1.8 MB), unchanged | text detection, first pass |
| `det_v6small` | PP-OCRv6 small detector (9.9 MB), unchanged | text detection, second pass |
| `rec_v6tiny` | PP-OCRv6 tiny recogniser, output layer cut to 71 classes (2.2 MB) | cheap first reading of every box |
| `rec_v6small` | PP-OCRv6 small recogniser, output layer cut from 18,710 to 71 classes (12.1 MB) | reading of identifier-like boxes |

The 71 classes: CTC blank, `0-9`, `A-Z`, `a-z`, `- / . : # ( )` and space. The cut keeps the
columns of the last MatMul + Add before the Softmax. The class list is in the model's `character`
metadata and in `<tag>.chars` beside the model (one class per line in output order; line 1
`<blank>`, `<space>` for the space). The Lambda image converts the models to ORT format for a
minimal ONNX Runtime (`lambda/Dockerfile.rs`).

## Steps

1. **Decode.** JPEG, PNG or BMP to RGB; apply the EXIF orientation; shrink to `full_max` (2,000 px)
   on the long side if larger (triangle filter, step 2). The bench page and the stand-in send
   photos at most 1,600 px (HEIC is converted by them).
   - **Size check first** (`img::decode_capped`): the header gives the size and pixel format; the
     decode's memory (decoder buffer, RGB copy, EXIF turn, a progressive JPEG's coefficients) must
     fit `Cfg::decode_budget`: 3/4 of (MemorySize - 96 MB), at least 16 MB (128 MB: 24 MB; 512 MB:
     312 MB; `decode_mb` sets it). A JPEG over the budget is decoded at 1/2, 1/4 or 1/8 of its size
     (DCT scaling, `jpeg-decoder`) when that fits; any other photo over it gets `retake` with the
     reason "photo too large to decode in this memory size" (size, need, budget). Photos within
     the budget decode exactly as before. Unit tests: `rs/core/src/img.rs` (`cargo test`).
2. **Detect** (first pass: `det`; second pass: `det2`).
   - Resize a copy so its long side is `det_side` (768) and each side is rounded to a multiple of
     32 (half to even); small photos are enlarged too. Resize = separable triangle filter whose
     support grows with the shrink factor (Pillow's BILINEAR), float sums, rounded to 8 bits.
   - Input: BGR planes, `v / 127.5 - 1`, shape 1 x 3 x H x W. Output: probability map H x W.
   - Bands: when H > `det_band` + 2 `det_overlap` (256 + 2 x 64), the network runs on bands of 256
     rows with up to 64 rows of context above and below (clipped at the edges); each band's own 256
     rows are copied into the map. This bounds the memory.
3. **Boxes from the map (DB post-processing, no OpenCV).**
   - Binary map `p > thresh` (0.3, compared in double precision), dilated by a 2 x 2 square (each
     pixel ORs its up, left and up-left neighbours).
   - Connected components (8-connected) from horizontal runs: runs on neighbouring rows that touch
     (including diagonally: `a.x0 <= b.x1 and b.x0 <= a.x1`, x1 exclusive) are joined with
     union-find (the smaller root wins).
   - Components ordered by root, then by pixel count, largest first (stable); at most 1,000.
     Score = mean probability over the component's pixels; drop it if fewer than 4 pixels or
     score < `box_thresh` (0.5).
   - Points = the 4 corners of every run (x0, y), (x1, y), (x0, y + 1), (x1, y + 1). Convex hull
     (monotone chain), then the minimum-area rectangle over the hull edges (first minimum).
     Long side `a`, short side `b`, unit vector `u` along `a` (pointing right for a level box,
     down for an upright one). Drop if `b < min_size` (3).
   - Grow by `d = a b unclip / (2 (a + b))` on every side (`unclip` 1.6); drop if `b` is then
     below 5.
   - A box whose long side is closer to vertical but squat (`a < 1.5 b`) is read level: `u` turns
     by -90 degrees and `a`, `b` swap.
   - Corners in the text's reading frame: start-top, end-top, end-bottom, start-bottom. For a level
     box "down" is +y; for an upright box it is -x (text turned 90 degrees clockwise).
   - Scale back to the decoded photo (clip to its size); keep the first `max_boxes` (80; tiers above).
4. **Cut strips from the full-resolution photo.** Each box is first lengthened by `cut_pad` (0.3)
   x its height at both ends. The strip is 48 px high and `round(48 x width / height)` wide (8 to
   1,600 px), sampled with Pillow's QUAD mapping (bilinear map of the four corners, pixel centres
   at +0.5, bilinear interpolation, black outside). A box more than 72 px high is first cut at its
   own size, then shrunk with the triangle filter.
5. **Recognise (cascade).**
   - Every box is read with `rec_fast` (rec_v6tiny). An upright box is read both ways (corners as
     given, and turned by 180 degrees in the reading frame) and the reading with the higher
     score x length is kept.
   - Boxes whose fast reading has at least `fast_min` (6) letters and digits, including a digit,
     are read again with `rec` (rec_v6small), in the better direction only; that reading replaces
     the fast one.
   - Batches: strips sorted by width; up to 8 per batch while (strips x padded width) <=
     `rec_cols_max` (1,024); padded on the right with zeros (after normalisation) to a multiple of 8.
   - Greedy CTC: best class per time step; repeats merged; blanks dropped; a character's
     probability is the highest of its steps (its 3 next classes at that step are kept); the line
     score is the mean of its characters; its position is (step + 0.5) / steps x padded width /
     strip width.
6. **Choose the identifier** (`rs/core/src/rules.rs`, from the earlier reader):
   - label words ("VIN", "Chassis No.", "Frame No.", "HIN", "Hull ID", "Serial No.", "S/N",
     "Engine No.", "PIN"; and `more_labels`: "Motor No."/"Motor Nr." (engine number),
     "Fahrgestell(-Nr.)" (VIN), "Crassis" (a misread "Chassis"), a lone "No." at a line start
     (serial)), with the identifier in the same line, the box to the right or the box below;
   - after a serial or engine label, a 1-4 letter word printed right before the number is its
     prefix (`serial_prefix`: "ABC 12345678" → `ABC12345678`);
   - shape: a 17-character VIN (`I`, `O`, `Q` read as `1`, `0`, `0`; at least 3 digits), a VIN
     split over neighbouring words of one line, a 12-character HIN; a HIN inside a 13-16 character
     word (a screw read as a letter); a 2-letter country code printed with its dash (`US-`, `FR-`)
     stays in front of the HIN (`USMB...`), otherwise only the 12 characters;
   - VIN windows: in an 18-24 character word (`vin_window_max`), a 17-character window or (18) a
     one-character deletion; in a 16-character word, one lost character put back in the maker
     code. Taken only when exactly one option has a valid mandatory check digit, else exactly one
     option starts with a known maker code (`KNOWN_WMI`); always `review`;
   - last resort: the longest word with letters and digits (always `review`); with no candidate
     at all, the best-read all-digit word of 5-8 digits (`short_serial`, always `review`);
   - candidates ranked: vehicle identifier first, then status, kind, valid check digit, label, score.
7. **Status** (`ok` only with proof, else `review` or `retake`): the earlier reader's rules (check digit in
   regions that always use it, label plus score in others, HIN format plus score, two valid VINs in
   one photo → `review`); a VIN joined from several words needs a valid check digit for `ok`; a VIN
   with no label is `ok` only if its text is at least `shape_ok_min_h` (20) px high in the photo
   (with or without a check digit).
   After the choice, `ok_policy=no_unchecked_kinds` turns a serial, HIN or chassis answer into
   `review` (no check exists for them).
8. **Extra passes, only when needed.**
   - A 17-character VIN whose check digit fails: its line is cut again 15% wider on each side (plus
     `cut_pad`) and re-read with `rec` (as is, then contrast-stretched with a 1% cut-off);
     agreement keeps it, a valid mandatory check digit replaces it, disagreement makes it `review`.
   - **Orientation** (`orient`, on in every tier). The probe reads up to `orient_boxes` (6) text
     lines (long side at least 2.5 times the short side, tallest first), each only its middle
     part of `orient_len` (10) text heights, both ways along the line, with the first reader. Each
     reading votes for its reading direction (right, down, left, up) with score x letters and
     digits. The probe asks for a clockwise turn of 90 or 270 when up or down wins and beats its
     opposite `orient_side` (1.5) times, and of 180 when left beats right `orient_flip` (1.5) times.
     It runs (a) right after the first detection when the up-or-down text lines are longer in
     total than the across ones: then the photo as it is is not read at all; (b) after the first
     pass when it located no 17-character VIN (`orient_when` `no_vin`; `not_ok` also when the
     answer is not ok). After a turn, the photo as it is gets no second pass; the turned photo
     gets the normal passes (no further probe), and its answer replaces the first one when it
     ranks higher (status, then text, then a valid check digit, then confidence) or when the photo
     as it is was not read. Lines that run up or down are still read both ways in every pass.
   - No 17-character VIN located and no `ok` answer: the second pass runs `det2` (det_v6small) on a
     CLAHE copy (clip 3, 8 x 8 tiles) of a copy whose long side is `det2_side` (640), and the
     strips are contrast-stretched; its answer replaces the first one only if it ranks higher
     (ignoring score).
   - **Zoom** (`zoom`, full and top tiers): when the answer is weak (`zoom_when` `last`: none or
     a last-resort word; `weak` also takes a 17-character VIN whose check digit fails, or fewer than
     17 characters after a VIN label), a crop around the chosen line (else the most identifier-like line), `zoom_pad`
     (2) line heights around it, is enlarged to `zoom_side` (1,280) px on its long side (at most
     `zoom_up_max` 3 times) for the first detector (`zoom_det2` off); its lines are read and the
     rules choose again; the crop's answer replaces the answer only when it ranks higher.
   - **Retry** (`retry`): when the answer is none or a last-resort word ("longest word", "short
     number"), the photo (turned, if the answer came from the turned photo) is read again by the
     passes with the first detector at `retry_side` (1,280) px; in the lite tier at
     `retry_fallback` (960) px when only that fits the work guard. Its answer is taken unless it
     ranks lower. With `retry_when` `wrong` (the
     default), the retry also runs when the answer is a VIN that is known to be wrong or
     incomplete: not `ok`, and not 17 characters, or a check digit that fails where the region
     always uses it (`1`-`5`, `L`, maker `MH1`). Then the retry's answer replaces it only when it
     is a VIN proven by its check digit (17 characters, a region that always uses it, the check
     digit valid, at least 2 letters: a ruler or a row of numbers can pass the check digit by
     chance) with another text. Small text in a wide shot is found at the
     larger input. In the full and top tiers the retry runs no second pass and no zoom of its own
     (`retry_pass2`, `retry_zoom` off); in the lite and mid tiers it runs the second pass. An
     answer of the retry is at most `review` (a misread VIN whose check digit passed by chance was
     `ok` on dev at 512 MB). Inputs wider than
     768 px get detector bands of the same pixel count (`det_band_w`), which bounds the memory.
   - **Second view** (`view2`, off in every tier): after the retry, when the answer is still weak
     or a VIN known to be wrong, the passes run again with `det2` (det small, the author's
     reader's detector) as the first detector at `view2_side` (992) px over the whole photo; the
     same choice rule as the retry with `retry_when` `wrong`, and the answer is at most `review`.
     It is a switch only: it reads 1 dev photo more at 3,008 MB for 65% more CPU (docs/RESULTS.md).
   - A one-character repair with the check digit (look-alike characters; a lost maker-code
     character for `MH1`); with `maker_fill`, 2 or 3 lost characters of `MH1`, or `MM` for `MH`,
     put back when the check digit then passes; always `review`.
9. **Lambda runtime loop** (`rs/cli/src/main.rs`): per invocation the trace id goes to
   `_X_AMZN_TRACE_ID` and the time left (`Lambda-Runtime-Deadline-Ms`) to the work guard; a panic
   is caught and posted as the invocation's error (`Runtime.HandlerPanic`), then the reader is
   made again, so the environment stays warm.
10. **Answer.** `text`, `vin`, `kind` (vin, hin, serial, other), `confidence` (line score),
   `candidates`, `checksum_ok`, `orientation` (the clockwise turn, 0, 90, 180 or 270, that makes the
   chosen line read left to right: the photo's turn plus the line's own direction), `status`,
   `reason`, `method` (ends in "photo turned N degrees" after a turn), `box` (corners in the photo
   as turned), `items` (every line read, in the photo as turned). The Lambda
   adds the bench API's fields and `lambda{cold, memory_mb, maxrss_mb, init_s}`.
