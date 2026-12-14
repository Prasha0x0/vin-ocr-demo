"""Identifier rules of the candidate reader: which text on a plate is the identifier, and how sure
the reader may be. Pure Python on (box, text, score) lines, so it ports to JavaScript or C++ as is.

Origin: the earlier reader (prior/pc-reader/ocr_vin.py, run 14), with its rules, thresholds and
reasons kept. Changes against it are listed in docs/RESULTS.md (dev table) and
extract/vin/PIPELINE.md.

A line is a dict: {"box": [[x, y] x 4], "text": str, "score": float, "chars": [(char, prob, x_frac)]}.
A candidate is a dict: kind, text, raw, score, box, method, label, joined; judge() adds status,
reason and checksum_ok.
"""
import re

MIN_ID_LEN = 6           # text after a VIN/HIN label shorter than this is ignored
MIN_SERIAL_LEN = 4
CHASSIS_MAX_LEN = 11     # a number taken after a "Chassis" label is always shorter than 12 characters
MIN_VIN_DIGITS = 3       # digits the OCR itself must have read in a VIN
OK_SCORE = 0.90          # OCR confidence needed for `ok` when a check digit confirms the text
OK_SCORE_UNCHECKED = 0.95  # ... and when nothing can confirm it (HIN, serial, non-checked VIN)
OK_SCORE_NO_PROOF = 0.99   # ... and for a non-checked VIN with no label next to it either
CHECK_DIGIT_REGIONS = "12345L"  # first characters where the check digit is mandatory
CHECKED_MAKERS = ("MH1",)       # makers outside those regions that always use the check digit
LOOK_ALIKE = {"H": "LM1N", "L": "H1", "M": "HN", "N": "HM", "1": "HL7", "7": "1",
              "J": "3", "3": "J8B", "B": "83", "8": "B3", "D": "0", "0": "D",
              "S": "5", "5": "S", "Z": "2", "2": "Z", "G": "6", "6": "G", "E": "F", "F": "E"}
VIN_FIX = str.maketrans({"I": "1", "O": "0", "Q": "0"})

# Switches for the changes measured on dev one at a time (docs/RESULTS.md, section 2).
# reader.Reader sets them from its settings of the same names.
OPTS = {
    "hin_inside": True,      # a HIN found inside a longer word; the country prefix (US-, FR-) dropped
    "vin_windows": True,     # a VIN inside an 18-20 character word, or 16 characters + 1 lost (known maker codes)
    "joined_needs_check": True,  # a VIN made by joining words is `ok` only with a valid check digit
    "ok_policy": "no_unchecked_kinds",  # which answers may stay `ok` at the end (the choice itself is unchanged):
                             # all | no_unchecked_kinds (serial, HIN, chassis -> review) | checked (only VINs
                             # whose check digit is valid where it is mandatory)
    "ok_min_char": 0.0,      # `ok` also needs every character of the answer read with at least this probability
}
# World manufacturer identifiers (ISO 3780) seen often on these plates; used only to choose
# between windows of a too-long reading or to put back one lost character, never for `ok`.
KNOWN_WMI = ("1HG", "1FT", "1FA", "1G1", "1GC", "1N4", "2HG", "2T1", "3VW", "4T1", "5YJ", "JHM", "JTD", "JTM",
             "JN1", "JMZ", "KMH", "KNA", "KLA", "KMU", "LGJ", "LSV", "MH1", "MH3", "MH8", "MHK", "MHR", "MR0",
             "NM0", "SB1", "SAL", "TMB", "TMA", "U5Y", "VF1", "VF3", "VF7", "VSS", "WAU", "WBA", "WDB",
             "WDC", "WDD", "WF0", "WME", "WP0", "WVG", "WVW", "W0L", "XWE", "YV1", "ZAR", "ZFA", "ZFF", "ZHW")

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

VALUES = dict(zip("ABCDEFGHJKLMNPRSTUVWXYZ", [1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 3, 4, 5, 7, 9, 2, 3, 4, 5, 6, 7, 8, 9]))
WEIGHTS = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]
VIN_RE = re.compile(r"[A-HJ-NPR-Z0-9]{17}")
HIN_RE = re.compile(r"(?:[A-Z]{2}-)?[A-Z]{3}[A-HJ-NPR-Z0-9]{5}[A-L][0-9]{3}")
STATUS_RANK = {"ok": 2, "review": 1, "retake": 0}
KIND_RANK = {"vin": 3, "hin": 2, "chassis_short": 2, "serial": 1, "engine": 0, "": 0}
# the ground truth's kinds (vin | hin | serial | other)
OUT_KIND = {"vin": "vin", "hin": "hin", "chassis_short": "serial", "serial": "serial", "engine": "serial", "": "other"}


def alnum(text):
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def check_digit_ok(vin):
    if not VIN_RE.fullmatch(vin):
        return False
    total = sum((int(c) if c.isdigit() else VALUES[c]) * w for c, w in zip(vin, WEIGHTS))
    r = total % 11
    return vin[8] == ("X" if r == 10 else str(r))


def must_have_check_digit(vin):
    return vin[0] in CHECK_DIGIT_REGIONS or vin.startswith(CHECKED_MAKERS)


def repair_one_character(vin):
    fixes = []
    for i, ch in enumerate(vin):
        for other in LOOK_ALIKE.get(ch, ""):
            fixed = vin[:i] + other + vin[i + 1:]
            if check_digit_ok(fixed) and must_have_check_digit(fixed):
                fixes.append((fixed, f"character {i + 1} changed from {ch} to {other}"))
    return fixes[0] if len(fixes) == 1 else None


def complete_maker(text):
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
    """A reading one character off is repaired with the check digit; always `review`."""
    if c["status"] == "ok":
        return
    if c["kind"] == "vin" and len(c["text"]) == 17 and c["checksum_ok"] is False:
        found = repair_one_character(c["text"])
    elif c["kind"] in ("", "vin") and len(c["text"]) == 16:
        found = complete_maker(c["text"])
    else:
        return
    if not found:
        return
    c.setdefault("other_reading", c["text"])
    c["text"], what = found
    c["kind"], c["checksum_ok"], c["status"] = "vin", True, "review"
    c["method"] += ", repaired with the check digit"
    c["reason"] = f"{what} so that the check digit is valid: confirm against the photo"


def as_vin(raw):
    if len(raw) != 17 or sum(c.isdigit() for c in raw) < MIN_VIN_DIGITS:
        return None
    fixed = raw.translate(VIN_FIX)
    return fixed if VIN_RE.fullmatch(fixed) else None


def split_words(text, offset=0):
    return [(m.group(), m.start() + offset, m.end() + offset) for m in re.finditer(r"\S+", text)]


HIN_CORE = re.compile(r"[A-Z]{3}[A-HJ-NPR-Z0-9]{5}[A-L][0-9]{3}")


def vin_windows(a):
    """A VIN hidden in a reading that is 1-3 characters too long, or 1 too short (kind "vin_w").
    Too long: every 17-character window and every single-character deletion. Too short: one lost
    character put back in the maker code (first 3 characters). A choice is made only when exactly
    one option has a valid check digit in a region that always uses one, else exactly one option
    starts with a known maker code; otherwise nothing."""
    opts = set()
    if 18 <= len(a) <= 20:
        opts |= {a[i:i + 17] for i in range(len(a) - 16)}
        if len(a) == 18:
            opts |= {a[:i] + a[i + 1:] for i in range(18)}
    elif len(a) == 16:
        for i in range(3):
            for ch in "ABCDEFGHJKLMNPRSTUVWXYZ0123456789":
                v = a[:i] + ch + a[i:]
                if v[:3] in KNOWN_WMI:
                    opts.add(v)
    vins = {v for v in (as_vin(o) for o in opts) if v}
    checked = {v for v in vins if check_digit_ok(v) and must_have_check_digit(v)}
    if len(checked) == 1:
        return checked.pop()
    if checked:
        return None
    known = {v for v in vins if v[:3] in KNOWN_WMI}
    return known.pop() if len(known) == 1 else None


def shaped_ids(text, offset=0):
    """Identifiers recognised by shape: [(kind, id_text, start, end), ...]."""
    words = split_words(text, offset)
    out = []
    for i, (w, s, e) in enumerate(words):
        printed = w.upper().strip(".,:;()[]*")
        if HIN_RE.fullmatch(printed):
            out.append(("hin", printed[3:] if OPTS["hin_inside"] and printed[2:3] == "-" else printed, s, e))
        elif OPTS["hin_inside"] and 12 < len(alnum(w)) <= 16 and HIN_CORE.fullmatch(alnum(w)[-12:]):
            out.append(("hin", alnum(w)[-12:], s, e))     # a country prefix or a screw read as a letter
        vin = as_vin(alnum(w))
        if vin:
            out.append(("vin", vin, s, e))
        elif OPTS["vin_windows"]:
            vw = vin_windows(alnum(w))
            if vw:
                out.append(("vin_w", vw, s, e))
        joined, j = alnum(w), i
        while j + 1 < len(words) and len(joined) < 17:
            j += 1
            joined += alnum(words[j][0])
            vin = as_vin(joined)
            if vin:
                out.append(("vin", vin, s, words[j][2]))
    return out


def after_label(kind, text, offset=0):
    if kind == "chassis_short":
        vins = [c for c in shaped_ids(text, offset) if c[0] in ("vin", "vin_w")]
        if vins:
            return min(vins, key=lambda c: (not check_digit_ok(c[1]), c[2]))
    shaped = [c for c in shaped_ids(text, offset) if c[0] == kind or (kind == "vin" and c[0] == "vin_w")]
    if shaped:
        return min(shaped, key=lambda c: (not check_digit_ok(c[1]), c[2]))
    for w, s, e in split_words(text, offset):
        printed = w.upper().strip(".,:;()[]*")
        a = alnum(printed)
        if not re.search(r"\d", a):
            continue
        if kind in ("serial", "engine") and len(a) >= MIN_SERIAL_LEN:
            return kind, printed, s, e
        if kind in ("vin", "hin") and len(a) >= MIN_ID_LEN:
            return kind, a, s, e
        if kind == "chassis_short" and MIN_ID_LEN <= len(a) <= CHASSIS_MAX_LEN:
            return kind, a, s, e
    return None


def bounds(box):
    xs = [p[0] for p in box]
    ys = [p[1] for p in box]
    return min(xs), min(ys), max(xs), max(ys)


def part_box(line, start, end):
    """Corners of characters text[start:end] of a line, from the recogniser's character positions."""
    box, text = line["box"], line["text"]
    if (start, end) == (0, len(text)) or not line.get("chars"):
        return [list(map(float, p)) for p in box]
    xs = [x for _, _, x in line["chars"]]
    n = len(xs)
    lo = xs[start] if start < n else 0.0
    hi = xs[end - 1] if 0 < end <= n else 1.0
    pad = 0.5 / max(n, 1)
    fs, fe = max(0.0, lo - pad), min(1.0, hi + pad)
    tl, tr, br, bl = [list(map(float, p)) for p in box]
    lerp = lambda a, b, f: [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f]  # noqa: E731
    return [lerp(tl, tr, fs), lerp(tl, tr, fe), lerp(bl, br, fe), lerp(bl, br, fs)]


def find_candidates(lines):
    """All identifier candidates in one set of read lines."""
    cands = []

    def add(found, line, method, label):
        kind, ident, s, e = found
        text = line["text"]
        window = kind == "vin_w"
        probs = [p for ch, p, _ in (line.get("chars") or [])[s:e] if ch != " "]
        cands.append({"kind": "vin" if window else kind, "text": ident, "raw": text[s:e], "score": line["score"],
                      "cmin": min(probs) if probs else line["score"],
                      "box": part_box(line, s, e), "method": method + (", window" if window else ""),
                      "label": label, "line": line, "window": window,
                      "joined": bool(re.search(r"\s", text[s:e].strip()))})

    for i, line in enumerate(lines):
        text = line["text"]
        for kind, pattern in LABELS:
            m = pattern.search(text)
            if not m:
                continue
            found = after_label(kind, text[m.end():], m.end())
            if found:
                add(found, line, "label, same line", True)
                break
            if any(len(alnum(w)) >= MIN_ID_LEN and re.search(r"\d", w) for w, _, _ in split_words(text[m.end():])):
                break
            x1, y1, x2, y2 = bounds(line["box"])
            h = y2 - y1
            others = [(j, *bounds(o["box"])) for j, o in enumerate(lines) if j != i]
            right = [(bx1 - x2, j) for j, bx1, by1, bx2, by2 in others
                     if bx1 >= x2 - h and min(y2, by2) - max(y1, by1) > 0.4 * h]
            below = [(by1 - y2, j) for j, bx1, by1, bx2, by2 in others
                     if by1 >= y2 - 0.3 * h and by1 - y2 < 3 * h and bx1 < x2 + 2 * h and bx2 > x1 - 2 * h]
            for group, method in ((right, "label, to the right"), (below, "label, below")):
                for _, j in sorted(group):
                    t = lines[j]["text"]
                    if any(pat.search(t) for _, pat in LABELS):
                        continue
                    found = after_label(kind, t)
                    if found:
                        add(found, lines[j], method, True)
                        break
                else:
                    continue
                break
            break

    for line in lines:
        for found in shaped_ids(line["text"]):
            if not any(c["text"] == found[1] for c in cands):
                add(found, line, "shape", False)

    if not cands:
        best = None
        for line in lines:
            for w, s, e in split_words(line["text"]):
                a = alnum(w)
                if len(a) >= 8 and re.search(r"\d", a) and re.search(r"[A-Z]", a):
                    if best is None or (len(a), line["score"]) > best[0]:
                        best = ((len(a), line["score"]), ("", a, s, e), line)
        if best:
            add(best[1], best[2], "longest word", False)
    return cands


def judge(c):
    """(status, reason); sets checksum_ok."""
    status, reason = _judge(c)
    if status == "ok" and c.get("cmin", 1.0) < OPTS["ok_min_char"]:
        return "review", f"{reason}, but one character was read with confidence {c['cmin']:.2f} (below {OPTS['ok_min_char']:g})"
    return status, reason


def _judge(c):
    kind, text, score, label = c["kind"], c["text"], c["score"], c["label"]
    c["checksum_ok"] = None
    low = f"OCR confidence {score:.2f} is below "
    if kind == "vin" and len(text) == 17:
        c["checksum_ok"] = check_digit_ok(text)
        where = "after a VIN label" if label else "found by its shape"
        if c.get("window"):
            return "review", f"17 characters taken out of a reading of {len(alnum(c['raw']))}: confirm against the photo"
        if OPTS["joined_needs_check"] and c.get("joined") and not c["checksum_ok"]:
            return "review", "17 characters made by joining separate words, no valid check digit: may be ordinary text"
        if c["checksum_ok"]:
            if score >= OK_SCORE:
                return "ok", f"17 characters {where}, check digit valid"
            return "review", f"check digit valid but {low}{OK_SCORE}"
        if text[0] in CHECK_DIGIT_REGIONS:
            return "review", "check digit fails for a North American or Chinese VIN: a misread is likely"
        if label and score >= OK_SCORE_UNCHECKED:
            return "ok", "17 characters after a VIN label; check digit not used in this region"
        if not label and c.get("joined"):
            return "review", ("17 characters made by joining separate words, no VIN label and no "
                              "valid check digit: may be ordinary text")
        if not label and score >= OK_SCORE_NO_PROOF:
            return "ok", "17 characters found by its shape, read with very high confidence; check digit not used in this region"
        if not label:
            return "review", f"17 characters, check digit not used in this region, no VIN label and {low}{OK_SCORE_NO_PROOF}"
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
    vehicle_id = c["kind"] in ("vin", "hin", "chassis_short") and (
        c["label"] or c["checksum_ok"] is True or c["status"] == "ok")
    return (vehicle_id, STATUS_RANK[c["status"]], KIND_RANK[c["kind"]], c["checksum_ok"] is True,
            c["label"], c["score"])


def final_status(c):
    """The `ok_policy` switch, applied to the chosen answer only."""
    if c["status"] != "ok" or OPTS["ok_policy"] == "all":
        return
    proven = c["kind"] == "vin" and c["checksum_ok"] is True and must_have_check_digit(c["text"])
    if OPTS["ok_policy"] == "no_unchecked_kinds" and c["kind"] == "vin":
        return
    if OPTS["ok_policy"] == "checked" and proven:
        return
    c["status"] = "review"
    c["reason"] += "; no check exists for this answer, so a person confirms it"


def choose(lines):
    """(best candidate or None, all candidates) for one set of lines."""
    cands = find_candidates(lines)
    for c in cands:
        c["status"], c["reason"] = judge(c)
    if not cands:
        return None, []
    best = max(cands, key=rank)
    valid = {c["text"] for c in cands if c["kind"] == "vin" and c["checksum_ok"]}
    if best["status"] == "ok" and best["kind"] == "vin" and len(valid) > 1:
        best["status"] = "review"
        best["reason"] = "two different valid VINs in the photo: " + ", ".join(sorted(valid))
    return best, cands
