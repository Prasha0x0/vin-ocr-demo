"""Read the identifier (VIN, HIN or serial) from each photo with RapidOCR.

Every photo gets a result with a status:
    ok      the identifier was read and passed the checks
    review  something was read, but it cannot be trusted without a person
    retake  nothing usable was read

How the identifier is found:
  1. After a label. "VIN", "Frame No." mean a VIN; "HIN" and "Hull ID" mean
     a HIN; "Serial No.", "S/N" mean a serial; "Engine No." means an engine
     number, which is never returned as `ok`. "Chassis" and
     "Chassis No." are followed either by a full 17-character VIN, or by a
     short chassis number: apart from a VIN, only a number of fewer than 12
     characters is taken after it.
     The identifier is the text after the label: in the same line, in the box
     to its right, or in the box just below.
  2. By shape, anywhere in the photo: a 17-character word that looks like a
     VIN, or a 12-character word that looks like a HIN.
  3. Last resort: the longest single word with letters and digits. This is
     always returned as `review`, never as `ok`.

How the status is decided:
  - 17-character VIN, check digit valid                      -> ok
  - 17-character VIN from North America or China, check fails -> review
  - 17-character VIN from another region (check digit not used there):
        after a VIN label and read with high confidence      -> ok
        no label, one unbroken word, very high confidence (0.99) -> ok
        otherwise                                            -> review
  - VIN label but not 17 characters (short, partial, pre-1981) -> review
  - short chassis number after a Chassis label               -> review
  - HIN with a valid format, or a serial after a label (no check exists):
        read with high confidence                            -> ok
        otherwise                                            -> review
  - two different valid VINs in one photo                    -> review
  - no text, no identifier, or the photo cannot be opened    -> retake

A 17-character VIN that no check digit confirms gets a second opinion: its
line is cut out, enlarged and read again on its own. If the two readings
disagree the status is `review`; if the strip gives a VIN with a valid check
digit, that one is taken.

A reading that is one character off is repaired with the check digit, for
regions and makers that always have a valid one (North America, China, Honda
Indonesia MH1): one look-alike character swapped (ML1... -> MH1...), or a lost
first character put back (H1J... -> MH1J...). A repaired text is always
`review`, and the text as read is kept in `candidates`.

If no VIN line was located and the photo is not `ok` as it is, it is read
again with boosted local contrast (CLAHE, for stamped and embossed text).
The shape of the text boxes shows which way the text runs: a photo whose text
runs up and down is turned by 90 degrees and read again. At most three
whole-photo reads are made. --no-enhance and --no-rotate switch the extra
reads off.

Usage:
    python ocr_vin.py <photo or folder> [output folder] [--no-rotate] [--no-enhance] [--second-read NAME] [--size N]

Options (see docs/RESULTS.md 4.6):
--second-read NAME  the image for the second read: clahe (the default),
                    blackhat, hats (black-hat and top-hat) or sobel
--size N            resize every photo so that its longer side is N pixels.
                    The default is 768, chosen on the dev photos: about a
                    third faster than the old rule with as many exact answers.
                    --size 0 gives the old rule of runs 1 to 13 (small photos
                    enlarged to 1000 px high, large ones reduced to 1600 px).

It writes into the output folder (default: a "vin_output" folder next to the
photo folder; it can never be the photo folder or inside it):
    <name>_vin.jpg   the photo with the identifier's box drawn
    vin_results.csv  one row per photo
"""

import csv
import re
import sys
from pathlib import Path

import cv2
import numpy as np
from rapidocr import RapidOCR

IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
MIN_HEIGHT = 1000        # with --size 0: small photos are enlarged to this height before OCR
MAX_SIDE = 1600          # with --size 0: large photos are reduced so the longer side is this many pixels:
                         # a 12-megapixel photo takes about three times longer per OCR pass
MIN_ID_LEN = 6           # text after a VIN/HIN label shorter than this is ignored
MIN_SERIAL_LEN = 4
CHASSIS_MAX_LEN = 11     # a number taken after a "Chassis" label is always shorter than 12 characters
MIN_VIN_DIGITS = 3       # digits the OCR itself must have read in a VIN
OK_SCORE = 0.90          # OCR confidence needed for `ok` when a check digit confirms the text
OK_SCORE_UNCHECKED = 0.95  # ... and when nothing can confirm it (HIN, serial, non-checked VIN)
OK_SCORE_NO_PROOF = 0.99   # ... and for a non-checked VIN with no label next to it either
LINE_SHAPE = 2.5         # a text box this many times longer than high (or higher than long)
                         # shows which way the text runs
UPRIGHT_SCORE = 0.90     # a photo with UPRIGHT_LINES lines read this clearly is upright:
UPRIGHT_LINES = 2        # it is not tried turned by 90, 180 and 270 degrees
STRIP_HEIGHT = 96        # the VIN line is cut out and enlarged to this height for a second read
CLAHE_CLIP = 3.0         # strength of the local-contrast boost for stamped or embossed text
CLAHE_TILE = 8           # the photo is boosted in an 8 x 8 grid of tiles
SECOND_READ = "clahe"    # the image for the second read: clahe, blackhat, hats or sobel (--second-read)
HAT_KERNEL = 0.02        # black-hat and top-hat: kernel size as a share of the photo's shorter side,
                         # a little wider than the strokes of the characters
SIZE = 768               # every photo is resized so that its longer side is this many pixels
                         # (--size N). 0 = the rule used up to run 13: MIN_HEIGHT and MAX_SIDE
CHECK_DIGIT_REGIONS = "12345L"  # first characters where the check digit is mandatory
# Makers outside those regions that still put a valid check digit in every VIN.
# MH1 (Honda Indonesia): all 64 frame numbers in the dev and test photos have one.
CHECKED_MAKERS = ("MH1",)
# Characters the OCR mixes up on stamped metal. Used only to repair ONE
# character of a VIN whose check digit fails, never to change a reading that passes.
LOOK_ALIKE = {"H": "LM1N", "L": "H1", "M": "HN", "N": "HM", "1": "HL7", "7": "1",
              "J": "3", "3": "J8B", "B": "83", "8": "B3", "D": "0", "0": "D",
              "S": "5", "5": "S", "Z": "2", "2": "Z", "G": "6", "6": "G", "E": "F", "F": "E"}

# A VIN never contains I, O or Q; OCR often reads 1 and 0 as those letters.
# This fix is applied ONLY to 17-character VIN candidates, never to other text.
VIN_FIX = str.maketrans({"I": "1", "O": "0", "Q": "0"})

NUM = r"(?:\s*(?:n[o0]\b\.?|number|num\b\.?|#))"
LABELS = [  # (kind, pattern) in the order they are tried
    ("vin", r"vehicle\s+identification" + NUM + "?"),
    ("chassis_short", r"ch[a4]s{1,2}[i1l]s{1,2}" + NUM + "?"),
    ("vin", r"\bframe" + NUM),
    ("vin", r"\bv\.?[i1l]\.?n\b\.?" + NUM + "?"),
    ("hin", r"\bhull\s*(?:id\b\.?|identification)?" + NUM + "?"),
    ("hin", r"\bh\.?[i1l]\.?n\b\.?" + NUM + "?"),
    ("serial", r"\bserial" + NUM + "?"),
    ("serial", r"\bs\s?/\s?n\b"),
    ("engine", r"\beng(?:ine)?\b\.?" + NUM),
    ("serial", r"\bp\.?i\.?n\b\.?" + NUM + "?"),
]
LABELS = [(k, re.compile(p + r"\s*[:.\-]?\s*", re.IGNORECASE)) for k, p in LABELS]

VALUES = dict(zip("ABCDEFGHJKLMNPRSTUVWXYZ",
                  [1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 3, 4, 5, 7, 9, 2, 3, 4, 5, 6, 7, 8, 9]))
WEIGHTS = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]
VIN_RE = re.compile(r"[A-HJ-NPR-Z0-9]{17}")
HIN_RE = re.compile(r"(?:[A-Z]{2}-)?[A-Z]{3}[A-HJ-NPR-Z0-9]{5}[A-L][0-9]{3}")

STATUS_RANK = {"ok": 2, "review": 1, "retake": 0}
KIND_RANK = {"vin": 3, "hin": 2, "chassis_short": 2, "serial": 1, "engine": 0, "": 0}


# ---------- text helpers ----------

def alnum(text):
    """Letters and digits only, upper case. No character is changed."""
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def check_digit_ok(vin):
    """True if the 9th character is the correct VIN check digit (49 CFR 565)."""
    if not VIN_RE.fullmatch(vin):
        return False
    total = sum((int(c) if c.isdigit() else VALUES[c]) * w for c, w in zip(vin, WEIGHTS))
    r = total % 11
    return vin[8] == ("X" if r == 10 else str(r))


def must_have_check_digit(vin):
    """True for a VIN from a region or maker where the check digit is always valid."""
    return vin[0] in CHECK_DIGIT_REGIONS or vin.startswith(CHECKED_MAKERS)


def repair_one_character(vin):
    """A 17-character VIN whose check digit fails: swap ONE character for a
    look-alike. Returns (repaired VIN, description) when exactly one swap gives
    a valid check digit in a region or maker that always has one, else None."""
    fixes = []
    for i, ch in enumerate(vin):
        for other in LOOK_ALIKE.get(ch, ""):
            fixed = vin[:i] + other + vin[i + 1:]
            if check_digit_ok(fixed) and must_have_check_digit(fixed):
                fixes.append((fixed, f"character {i + 1} changed from {ch} to {other}"))
    return fixes[0] if len(fixes) == 1 else None


def complete_maker(text):
    """A 16-character reading that is a known maker's VIN with one of its first
    three characters lost (H1J... or M1J... for MH1J...). Returns (VIN, description)
    when putting the character back gives a valid check digit, else None."""
    if len(text) != 16:
        return None
    fixes = set()
    for maker in CHECKED_MAKERS:
        for i in range(3):
            if text[:2] == maker[:i] + maker[i + 1:]:
                fixed = maker + text[2:]
                if check_digit_ok(fixed):
                    fixes.add((fixed, f"lost character {i + 1} ({maker[i]}) put back"))
    return fixes.pop() if len(fixes) == 1 else None


def repair(c):
    """Ideas 1 and 2: use the check digit to repair a reading that is one
    character off. The repaired text is always `review`: the check digit shows
    the repair is likely, not that it is certain (a wrong repair passes 1 time in 11)."""
    if c["status"] == "ok":
        return                                     # an accepted reading is never changed
    if c["kind"] == "vin" and len(c["text"]) == 17 and c["checksum_ok"] is False:
        found = repair_one_character(c["text"])
    elif c["kind"] in ("", "vin") and len(c["text"]) == 16:
        found = complete_maker(c["text"])
    else:
        return
    if not found:
        return
    c.setdefault("other_reading", c["text"])       # the text as it was read stays in `candidates`
    c["text"], what = found
    c["kind"], c["checksum_ok"], c["status"] = "vin", True, "review"
    c["method"] += ", repaired with the check digit"
    c["reason"] = f"{what} so that the check digit is valid: confirm against the photo"


def as_vin(raw):
    """The VIN for a 17-character word, or None if it does not look like one.

    Digits are counted BEFORE the I/O/Q fix, so a plain word such as
    "CORPORATION" is never turned into a candidate.
    """
    if len(raw) != 17 or sum(c.isdigit() for c in raw) < MIN_VIN_DIGITS:
        return None
    fixed = raw.translate(VIN_FIX)
    return fixed if VIN_RE.fullmatch(fixed) else None


def split_words(text, offset=0):
    return [(m.group(), m.start() + offset, m.end() + offset) for m in re.finditer(r"\S+", text)]


def shaped_ids(text, offset=0):
    """Identifiers recognised by shape: [(kind, id_text, start, end), ...]."""
    words = split_words(text, offset)
    out = []
    for i, (w, s, e) in enumerate(words):
        printed = w.upper().strip(".,:;()[]*")
        if HIN_RE.fullmatch(printed):
            out.append(("hin", printed, s, e))
        vin = as_vin(alnum(w))
        if vin:
            out.append(("vin", vin, s, e))
        # OCR sometimes splits one VIN in two: "JTMKD31V3 05035532"
        joined, j = alnum(w), i
        while j + 1 < len(words) and len(joined) < 17:
            j += 1
            joined += alnum(words[j][0])
            vin = as_vin(joined)
            if vin:
                out.append(("vin", vin, s, words[j][2]))
    return out


def after_label(kind, text, offset=0):
    """The identifier in the text that follows a label: (kind, id_text, start, end) or None."""
    if kind == "chassis_short":
        # "Chassis No." followed by a full 17-character VIN is a labelled VIN.
        vins = [c for c in shaped_ids(text, offset) if c[0] == "vin"]
        if vins:
            return min(vins, key=lambda c: (not check_digit_ok(c[1]), c[2]))
    shaped = [c for c in shaped_ids(text, offset) if c[0] == kind]
    if shaped:
        # for a VIN: one that passes the check digit first, then the first one
        return min(shaped, key=lambda c: (not check_digit_ok(c[1]), c[2]))
    for w, s, e in split_words(text, offset):
        printed = w.upper().strip(".,:;()[]*")
        a = alnum(printed)
        if not re.search(r"\d", a):
            continue                              # a word, not a number
        if kind in ("serial", "engine") and len(a) >= MIN_SERIAL_LEN:
            return kind, printed, s, e            # serials keep their dashes
        if kind in ("vin", "hin") and len(a) >= MIN_ID_LEN:
            return kind, a, s, e
        if kind == "chassis_short" and MIN_ID_LEN <= len(a) <= CHASSIS_MAX_LEN:
            return kind, a, s, e                  # 12 or more characters: not taken here
    return None


# ---------- geometry helpers ----------

def bounds(box):
    xs = [p[0] for p in box]
    ys = [p[1] for p in box]
    return min(xs), min(ys), max(xs), max(ys)


def word_gaps(img, box):
    """Blank gaps between words inside a line box, as fractions of its width."""
    x1, y1, x2, y2 = [int(round(v)) for v in bounds(box)]
    crop = img[max(y1, 0):y2, max(x1, 0):x2]
    if crop.size == 0:
        return []
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    _, ink = cv2.threshold(gray, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    if ink.mean() > 0.5:                     # light text on a dark plate
        ink = 1 - ink
    empty = ink.sum(axis=0) <= 1
    min_gap = max(3, int(0.25 * (y2 - y1)))
    w = crop.shape[1]
    gaps, start = [], None
    for c, e in enumerate(list(empty) + [False]):
        if e and start is None:
            start = c
        elif not e and start is not None:
            if c - start >= min_gap and start > 0 and c < w:
                gaps.append((start / w, c / w))
            start = None
    return gaps


def part_corners(img, box, text, start, end):
    """Corners of characters text[start:end] inside a line box."""
    if (start, end) == (0, len(text)):
        return [np.array(p, dtype=float) for p in box]
    n = max(len(text), 1)
    fs, fe = start / n, end / n
    gaps = word_gaps(img, box)
    if start > 0 and gaps:
        fs = min((g[1] for g in gaps), key=lambda g: abs(g - fs))
    if end < len(text) and gaps:
        fe = min((g[0] for g in gaps), key=lambda g: abs(g - fe))
    if fe <= fs:
        fs, fe = start / n, end / n
    tl, tr, br, bl = [np.array(p, dtype=float) for p in box]
    return [tl + (tr - tl) * fs, tl + (tr - tl) * fe, bl + (br - bl) * fe, bl + (br - bl) * fs]


def clahe(img):
    """Local contrast boost (CLAHE) on the brightness only, colours unchanged.

    Stamped and embossed characters have the same colour as the metal around
    them; only small shadows show them. CLAHE makes those shadows stronger.
    """
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    light, a, b = cv2.split(lab)
    light = cv2.createCLAHE(clipLimit=CLAHE_CLIP, tileGridSize=(CLAHE_TILE, CLAHE_TILE)).apply(light)
    return cv2.cvtColor(cv2.merge((light, a, b)), cv2.COLOR_LAB2BGR)


def dark_on_light(grey):
    """Stretch to the full range and invert: dark strokes on a light ground, as the OCR expects."""
    grey = cv2.normalize(grey, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    return cv2.cvtColor(255 - grey, cv2.COLOR_GRAY2BGR)


def hat_kernel(img):
    n = max(9, int(min(img.shape[:2]) * HAT_KERNEL) | 1)
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))


def blackhat(img):
    """Black-hat: keeps thin dark grooves (the shadow inside a stamped
    character) and removes slow changes of brightness, such as glare."""
    grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return dark_on_light(cv2.morphologyEx(grey, cv2.MORPH_BLACKHAT, hat_kernel(img)))


def hats(img):
    """Black-hat and top-hat together: thin strokes that are darker or lighter than the metal."""
    grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    kernel = hat_kernel(img)
    return dark_on_light(cv2.max(cv2.morphologyEx(grey, cv2.MORPH_BLACKHAT, kernel),
                                 cv2.morphologyEx(grey, cv2.MORPH_TOPHAT, kernel)))


def sobel(img):
    """Edge strength in both directions (the direction of the light is not known)."""
    grey = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (3, 3), 0)
    return dark_on_light(cv2.magnitude(cv2.Sobel(grey, cv2.CV_32F, 1, 0, ksize=3),
                                       cv2.Sobel(grey, cv2.CV_32F, 0, 1, ksize=3)))


SECOND_READS = {"clahe": clahe, "blackhat": blackhat, "hats": hats, "sobel": sobel}


def boost_contrast(img):
    """The image for the second read. CLAHE unless --second-read says otherwise."""
    return SECOND_READS[SECOND_READ](img)


ROTATE = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}


def unrotate(points, angle, w, h):
    """Map points found in the turned image back to the image before turning (w x h)."""
    if angle == 90:
        return [(y, h - 1 - x) for x, y in points]
    if angle == 180:
        return [(w - 1 - x, h - 1 - y) for x, y in points]
    if angle == 270:
        return [(w - 1 - y, x) for x, y in points]
    return list(points)


# ---------- finding and judging candidates ----------

def find_candidates(img, lines):
    """All identifier candidates in one OCR pass."""
    cands = []

    def add(found, box, text, score, method, label):
        kind, ident, s, e = found
        cands.append({"kind": kind, "text": ident, "raw": text[s:e], "score": score,
                      "box": part_corners(img, box, text, s, e), "method": method, "label": label,
                      "joined": bool(re.search(r"\s", text[s:e].strip()))})  # made from 2+ words

    for i, (box, text, score) in enumerate(lines):
        for kind, pattern in LABELS:
            m = pattern.search(text)
            if not m:
                continue
            found = after_label(kind, text[m.end():], m.end())
            if found:                                     # a) same line
                add(found, box, text, score, "label, same line", True)
                break
            if any(len(alnum(w)) >= MIN_ID_LEN and re.search(r"\d", w)
                   for w, _, _ in split_words(text[m.end():])):
                break   # the label has its own number here (e.g. a full VIN after "Chassis No."):
                        # do not take a number from a neighbouring field instead
            x1, y1, x2, y2 = bounds(box)
            h = y2 - y1
            others = [(j, *bounds(b)) for j, (b, t, s) in enumerate(lines) if j != i]
            right = [(bx1 - x2, j) for j, bx1, by1, bx2, by2 in others
                     if bx1 >= x2 - h and min(y2, by2) - max(y1, by1) > 0.4 * h]
            below = [(by1 - y2, j) for j, bx1, by1, bx2, by2 in others
                     if by1 >= y2 - 0.3 * h and by1 - y2 < 3 * h
                     and bx1 < x2 + 2 * h and bx2 > x1 - 2 * h]
            for group, method in ((right, "label, to the right"), (below, "label, below")):
                for _, j in sorted(group):                # nearest first
                    b, t, s = lines[j]
                    if any(pat.search(t) for _, pat in LABELS):
                        continue                          # that line is another labelled field
                    found = after_label(kind, t)
                    if found:
                        add(found, b, t, s, method, True)
                        break
                else:
                    continue
                break
            break                                         # one label per line

    for box, text, score in lines:                        # by shape, anywhere
        for found in shaped_ids(text):
            if not any(c["text"] == found[1] for c in cands):
                add(found, box, text, score, "shape", False)

    if not cands:                                         # last resort: longest word
        best = None
        for box, text, score in lines:
            for w, s, e in split_words(text):
                a = alnum(w)
                if len(a) >= 8 and re.search(r"\d", a) and re.search(r"[A-Z]", a):
                    if best is None or (len(a), score) > best[0]:
                        best = ((len(a), score), ("", a, s, e), box, text, score)
        if best:
            add(best[1], best[2], best[3], best[4], "longest word", False)
    return cands


def judge(c):
    """Set status, reason and checksum_ok on one candidate."""
    kind, text, score, label = c["kind"], c["text"], c["score"], c["label"]
    c["checksum_ok"] = None
    low = f"OCR confidence {score:.2f} is below "

    if kind == "vin" and len(text) == 17:
        c["checksum_ok"] = check_digit_ok(text)
        where = "after a VIN label" if label else "found by its shape"
        if c["checksum_ok"]:
            if score >= OK_SCORE:
                return "ok", f"17 characters {where}, check digit valid"
            return "review", f"check digit valid but {low}{OK_SCORE}"
        if text[0] in CHECK_DIGIT_REGIONS:
            return "review", "check digit fails for a North American or Chinese VIN: a misread is likely"
        if label and score >= OK_SCORE_UNCHECKED:
            return "ok", "17 characters after a VIN label; check digit not used in this region"
        if not label and c.get("joined"):
            # "PATENTED MAY 15 1917" has 17 characters too. Words joined together
            # are accepted only with proof: a valid check digit or a VIN label.
            return "review", ("17 characters made by joining separate words, no VIN label and no "
                              "valid check digit: may be ordinary text")
        if not label and score >= OK_SCORE_NO_PROOF:
            return "ok", "17 characters found by its shape, read with very high confidence; check digit not used in this region"
        if not label:
            return "review", (f"17 characters, check digit not used in this region, no VIN label "
                              f"and {low}{OK_SCORE_NO_PROOF}")
        return "review", f"check digit not used in this region and {low}{OK_SCORE_UNCHECKED}"
    if kind == "vin":
        return "review", f"after a VIN label but {len(text)} characters: short, partial or pre-1981 VIN"
    if kind == "chassis_short":
        return "review", f"{len(text)} characters after a Chassis label: a short chassis number, no check exists"
    if kind == "hin":
        if not HIN_RE.fullmatch(text):
            return "review", f"after a HIN label but not in the 12-character HIN format ({len(text)} characters)"
        if score >= OK_SCORE_UNCHECKED:
            return "ok", "HIN format valid (a HIN has no check digit)"
        return "review", f"HIN format valid but {low}{OK_SCORE_UNCHECKED}"
    if kind == "engine":
        return "review", "engine number after a label: it is not the vehicle's identifier"
    if kind == "serial":
        if score >= OK_SCORE_UNCHECKED:
            return "ok", "serial after a label (a serial has no check)"
        return "review", f"serial after a label but {low}{OK_SCORE_UNCHECKED}"
    return "review", "longest word with letters and digits; no label, cannot be verified"


def rank(c):
    # The vehicle's own identifier (VIN, chassis number, HIN) comes before any
    # other number on the plate, such as an engine or serial number, even when
    # that other number was read with more confidence.
    vehicle_id = c["kind"] in ("vin", "hin", "chassis_short") and (
        c["label"] or c["checksum_ok"] is True or c["status"] == "ok")
    return (vehicle_id, STATUS_RANK[c["status"]], KIND_RANK[c["kind"]], c["checksum_ok"] is True,
            c["label"], c["score"])


def read_once(engine, img):
    """One OCR pass. Returns (best candidate or None, all candidates, text was found,
    the photo looks upright, layout). layout is "wide" when the text lines run
    left to right, "tall" when they run up and down (a sideways photo), or None
    when the boxes do not show it."""
    # The switches are given on every call: RapidOCR keeps the last ones it was
    # given, and the strip re-read below turns the text search off.
    result = engine(img, use_det=True, use_cls=True, use_rec=True)
    if result.boxes is None or len(result.boxes) == 0:
        return None, [], False, False, None
    lines = [(box, text, float(score))
             for box, text, score in zip(result.boxes, result.txts, result.scores)]
    # Sideways text is read badly. Several clearly read lines mean the photo is upright.
    upright = sum(score >= UPRIGHT_SCORE and len(alnum(text)) >= 4
                  for _, text, score in lines) >= UPRIGHT_LINES
    # The shape of the text boxes shows which way the text runs, without reading it.
    sizes = [(x2 - x1, y2 - y1) for x1, y1, x2, y2 in (bounds(box) for box, _, _ in lines)]
    wide = sum(bw >= LINE_SHAPE * bh for bw, bh in sizes)
    tall = sum(bh >= LINE_SHAPE * bw for bw, bh in sizes)
    layout = "wide" if wide > tall else "tall" if tall > wide else None
    cands = find_candidates(img, lines)
    for c in cands:
        c["status"], c["reason"] = judge(c)
    if not cands:
        return None, [], True, upright, layout
    best = max(cands, key=rank)
    valid_vins = {c["text"] for c in cands if c["kind"] == "vin" and c["checksum_ok"]}
    if best["status"] == "ok" and best["kind"] == "vin" and len(valid_vins) > 1:
        best["status"] = "review"
        best["reason"] = "two different valid VINs in the photo: " + ", ".join(sorted(valid_vins))
    return best, cands, True, upright, layout


def read_strip(engine, view, box):
    """Cut out the line that holds the VIN, straighten and enlarge it, and read
    only that strip. Returns the 17-character VINs found as [(vin, score), ...].

    Only the text-reading model runs (no search for text in the whole photo),
    so this takes a few hundredths of a second. The strip is tried as it is
    and, if that gives no VIN, with boosted contrast.
    """
    tl, tr, br, bl = [np.array(p, dtype=np.float32) for p in box]
    width, height = float(np.linalg.norm(tr - tl)), float(np.linalg.norm(bl - tl))
    if width < 8 or height < 4:
        return []
    along, down = (tr - tl) / width, (bl - tl) / height
    mx, my = along * 0.3 * height, down * 0.15 * height      # a small margin round the line
    src = np.array([tl - mx - my, tr + mx - my, br + mx + my, bl - mx + my], dtype=np.float32)
    k = max(1.0, STRIP_HEIGHT / (1.3 * height))               # enlarge small lines
    out_w, out_h = int(round((width + 0.6 * height) * k)), int(round(1.3 * height * k))
    dst = np.array([[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]], dtype=np.float32)
    strip = cv2.warpPerspective(view, cv2.getPerspectiveTransform(src, dst), (out_w, out_h),
                                flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

    for boosted in (False, True):
        result = engine(boost_contrast(strip) if boosted else strip,
                        use_det=False, use_cls=True, use_rec=True)
        texts, scores = getattr(result, "txts", None), getattr(result, "scores", None)
        if not texts:
            continue
        found = [(ident, float(score)) for text, score in zip(texts, scores)
                 for kind, ident, _, _ in shaped_ids(text) if kind == "vin"]
        if found:
            return found
    return []


def check_with_strip(engine, view, c):
    """Second opinion for a 17-character VIN that no check digit confirms.

    - the strip gives a VIN with a valid check digit, from a region where the
      check digit is mandatory                        -> that VIN is taken
    - the strip gives the same VIN                    -> the better of the two scores counts
    - the strip gives a different VIN                 -> review: the two readings disagree
    - the strip gives no VIN                          -> nothing changes
    """
    found = read_strip(engine, view, c["box"])
    if not found:
        return
    # A check digit only proves something where it is mandatory. Elsewhere a
    # "valid" one happens by chance for 1 misread in 11.
    valid = [f for f in found if check_digit_ok(f[0]) and f[0][0] in CHECK_DIGIT_REGIONS]
    same = [f for f in found if f[0] == c["text"]]
    if valid:
        c["text"], c["score"] = max(valid, key=lambda f: f[1])
        c["raw"] = c["text"]
        c["method"] += ", strip re-read"
        c["status"], c["reason"] = judge(c)
    elif same:
        c["score"] = max(c["score"], same[0][1])
        c["method"] += ", strip agrees"
        c["status"], c["reason"] = judge(c)
    else:
        c["other_reading"] = found[0][0]
        c["status"] = "review"
        c["reason"] = f"two readings of the same line disagree: {c['text']} and {found[0][0]}"


def read_identifier(engine, path, rotate=True, enhance=True):
    """Read one photo. Returns a dict:
    {vin, kind, confidence, candidates[], checksum_ok, orientation, status, reason,
     method, raw_text, corners}
    `vin` holds the identifier whatever its kind. `corners` are in the pixels of
    the original photo. `orientation` is how far the photo was turned clockwise.
    """
    empty = {"vin": "", "kind": "", "confidence": 0.0, "candidates": [], "checksum_ok": None,
             "orientation": 0, "status": "retake", "reason": "", "method": "", "raw_text": "",
             "corners": []}
    img = cv2.imread(str(path))
    if img is None:
        return {**empty, "reason": "photo could not be opened"}

    scale = 1.0
    if SIZE:
        scale = SIZE / max(img.shape[:2])
        img = cv2.resize(img, None, fx=scale, fy=scale,
                         interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
    elif max(img.shape[:2]) > MAX_SIDE:
        scale = MAX_SIDE / max(img.shape[:2])
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    elif img.shape[0] < MIN_HEIGHT:
        scale = MIN_HEIGHT / img.shape[0]
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    h, w = img.shape[:2]

    # Whole-photo reads are the slow part, so at most three are made:
    #   1. the photo as it is
    #   then, if that is not `ok`:
    #   text runs left to right  -> 2. boosted contrast
    #   text runs up and down    -> 2. turned 90 degrees, 3. turned and boosted
    #   cannot tell              -> 2. boosted contrast,  3. turned 90 degrees
    # RapidOCR turns upside-down lines round by itself, so 180 and 270 are not tried.
    queue = [(0, False)]
    best, best_cands, best_angle, any_text, is_upright, vin_located = None, [], 0, False, False, False
    reads = 0
    while queue:
        angle, boosted = queue.pop(0)
        # Skipped when there is nothing to gain:
        # a turned read, when the photo is clearly upright or an identifier was found;
        # a boosted read, when the VIN line was located (its strip was re-read instead).
        if angle and not boosted and (is_upright or (best and best["method"] != "longest word")):
            continue
        if boosted and vin_located:
            continue
        view = boost_contrast(img) if boosted else img
        if angle:
            view = cv2.rotate(view, ROTATE[angle])
        cand, cands, text_found, upright, layout = read_once(engine, view)
        reads += 1
        any_text = any_text or text_found
        if reads == 1:
            is_upright = upright
            if layout == "tall" and rotate:
                queue = [(90, False)] + ([(90, True)] if enhance else [])
            else:
                queue = ([(0, True)] if enhance else []) + ([(90, False)] if rotate and layout is None else [])
        if cand and cand["kind"] == "vin" and len(cand["text"]) == 17:
            vin_located = True
            if cand["checksum_ok"] is False:       # nothing confirms it yet: read its strip again
                check_with_strip(engine, view, cand)
        # A later read wins only if its result is better in kind (status, check
        # digit, label), not just a slightly higher OCR score.
        if cand and (best is None or rank(cand)[:-1] > rank(best)[:-1]):
            if boosted:
                cand["method"] += ", contrast boosted"
            best, best_cands, best_angle = cand, cands, angle
        if best and best["status"] == "ok":
            break                                  # good enough: no more reads

    if best is None:
        reason = "no identifier found in the text" if any_text else "no text found"
        return {**empty, "reason": reason}

    repair(best)
    corners = unrotate([(float(x), float(y)) for x, y in best["box"]], best_angle, w, h)
    others = [best["other_reading"]] if best.get("other_reading") else []
    for c in sorted(best_cands, key=rank, reverse=True):
        if c["text"] != best["text"] and c["text"] not in others:
            others.append(c["text"])
    return {
        "vin": best["text"], "kind": best["kind"], "confidence": round(best["score"], 3),
        "candidates": others, "checksum_ok": best["checksum_ok"], "orientation": best_angle,
        "status": best["status"], "reason": best["reason"], "method": best["method"],
        "raw_text": best["raw"],
        "corners": [(int(round(x / scale)), int(round(y / scale))) for x, y in corners],
    }


# ---------- output ----------

def list_images(target):
    p = Path(target)
    if p.is_dir():
        return sorted(f for f in p.iterdir() if f.suffix.lower() in IMAGE_TYPES)
    return [p]


def draw(path, r, out_path):
    img = cv2.imread(str(path))
    colour = (0, 200, 0) if r["status"] == "ok" else (0, 165, 255)   # green ok, orange review
    cv2.polylines(img, [np.array(r["corners"], dtype=np.int32)], True, colour, 2)
    x, y = min(r["corners"], key=lambda p: (p[1], p[0]))
    cv2.putText(img, f"{r['vin']} [{r['status']}]", (max(x, 2), max(y - 6, 14)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)
    cv2.imwrite(str(out_path), img)


def take_option(args, name, allowed=None):
    """Take `name VALUE` out of the argument list and return VALUE (None if absent)."""
    if name not in args:
        return None
    i = args.index(name)
    if i + 1 >= len(args) or (allowed is not None and args[i + 1] not in allowed):
        print(f"{name} needs " + ("one of: " + ", ".join(allowed) if allowed else "a value"))
        sys.exit(1)
    value = args[i + 1]
    del args[i:i + 2]
    return value


def main():
    global SECOND_READ, SIZE
    flags = ("--no-rotate", "--no-enhance")
    args = [a for a in sys.argv[1:] if a not in flags]
    second = take_option(args, "--second-read", SECOND_READS)
    if second:
        SECOND_READ = second
    size = take_option(args, "--size")
    if size:
        if not size.isdigit() or 0 < int(size) < 64:
            print("--size needs a number of pixels, 64 or more, or 0 for the old rule")
            sys.exit(1)
        SIZE = int(size)
    rotate = "--no-rotate" not in sys.argv
    enhance = "--no-enhance" not in sys.argv
    if len(args) not in (1, 2):
        print(__doc__)
        sys.exit(1)

    images = list_images(args[0])
    if not images:
        print("No images found.")
        sys.exit(1)

    src = Path(args[0]).resolve()
    src_dir = src if src.is_dir() else src.parent
    out_dir = Path(args[1]).resolve() if len(args) == 2 else src_dir.parent / "vin_output"
    if out_dir == src_dir or src_dir in out_dir.parents:
        print(f"Output folder must not be the photo folder or inside it: {out_dir}")
        sys.exit(1)
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"Saving results to: {out_dir}\n")
    csv_path = out_dir / "vin_results.csv"

    engine = RapidOCR()  # load the models once
    counts = {"ok": 0, "review": 0, "retake": 0}

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["filename", "vin", "kind", "confidence", "checksum_ok", "orientation",
                         "status", "reason", "candidates", "method", "raw_text",
                         "x1", "y1", "x2", "y2", "x3", "y3", "x4", "y4"])
        for path in images:
            r = read_identifier(engine, path, rotate, enhance)
            counts[r["status"]] += 1
            checksum = "" if r["checksum_ok"] is None else str(r["checksum_ok"]).lower()
            coords = [v for pt in r["corners"] for v in pt] or [""] * 8
            writer.writerow([path.name, r["vin"], r["kind"], f"{r['confidence']:.3f}", checksum,
                             r["orientation"], r["status"], r["reason"],
                             " | ".join(r["candidates"]), r["method"], r["raw_text"], *coords])
            turned = f" turned {r['orientation']}" if r["orientation"] else ""
            print(f"{path.name}: {r['status'].upper():6} {r['vin'] or '-'}  "
                  f"({r['kind'] or '-'}{turned}, {r['confidence']:.2f})  {r['reason']}")
            if r["corners"]:
                draw(path, r, out_dir / f"{path.stem}_vin.jpg")

    print(f"\n{len(images)} photos: {counts['ok']} ok, {counts['review']} review, "
          f"{counts['retake']} retake")
    print(f"Results saved -> {csv_path}")


if __name__ == "__main__":
    main()
