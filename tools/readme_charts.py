"""Draw the pictures of README.md from the measured results.

    uv run --no-project --with resvg-py python tools/readme_charts.py

The numbers come from SCOREBOARD.md and measurements/augmented_curves.csv. The pictures go to
assets/readme/ (SVG and PNG).
"""

from __future__ import annotations

import csv
import re
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "readme"
FONT = "Segoe UI, Inter, Arial, sans-serif"
INK, MUTED, GRID = "#1F2A33", "#53606C", "#DCE3E9"
AMBER, GRAY, SLATE, PALE, PALE_AMBER = "#E39B2E", "#A9B4BE", "#5F7382", "#EEF2F5", "#FCEBD2"
GREEN, RED, DARK = "#3F8F5F", "#C1503C", "#1F2A33"
W = 1200


# ---- numbers

def scoreboard() -> dict[str, dict[str, float]]:
    """The rows of the result table in SCOREBOARD.md, by run name."""
    keys = "mem cpu vis photos err exact within1 cwrong retake p50 p95 init rss pkg cost".split()
    rows = {}
    for line in (ROOT / "SCOREBOARD.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"(\S+)\s+(?:baseline|candidate)\s+\S+\s+(.*?)\s+inspection ([\d.]+)% web ([\d.]+)%", line)
        if m:
            values = [v.strip("%") for v in m[2].split()]
            row = {k: float(v) if v != "-" else 0.0 for k, v in zip(keys, values)}
            rows[m[1]] = row | {"inspection": float(m[3]), "web": float(m[4])}
    return rows


def slowest() -> float:
    """The slowest warm photo at 3,008 MB, in seconds."""
    m = re.search(r"limits at 3,008 MB: handler_max_ms: (\d+) ms", (ROOT / "SCOREBOARD.md").read_text(encoding="utf-8"))
    return int(m[1]) / 1000


def curves() -> dict[tuple[str, str], float]:
    """Exact % on the test photos for each change and strength (full reader)."""
    path = ROOT / "measurements" / "augmented_curves.csv"
    with path.open(encoding="utf-8", newline="") as f:
        return {(r["transform"], r["strength"]): float(r["exact"]) for r in csv.DictReader(f)
                if r["pass"] == "full" and r["split"] == "test"}


# ---- drawing

class Svg:
    def __init__(self, h: int, bg: str = "#FFFFFF", line: str = GRID):
        self.h, self.parts = h, []
        self.rect(1, 1, W - 2, h - 2, bg, 18, line)

    def rect(self, x, y, w, h, fill, r=0, stroke=None, opacity=1.0):
        s = f' stroke="{stroke}" stroke-width="1.5"' if stroke else ""
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0):.1f}" height="{h:.1f}" rx="{r}" '
                          f'fill="{fill}" fill-opacity="{opacity}"{s}/>')

    def bar(self, x, y, w, h, fill):
        """A horizontal bar with a round end."""
        r = min(5, w / 2)
        self.parts.append(f'<path d="M{x:.1f},{y} h{w - r:.1f} q{r},0 {r},{r} v{h - 2 * r} q0,{r} -{r},{r} '
                          f'h-{w - r:.1f} Z" fill="{fill}"/>')

    def text(self, x, y, s, size=20, fill=INK, weight=400, anchor="start", family=FONT):
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{family}" font-size="{size}" fill="{fill}" '
                          f'font-weight="{weight}" text-anchor="{anchor}">{escape(str(s))}</text>')

    def lines(self, x, y, items, size=20, fill=INK, weight=400, step=1.35, anchor="start"):
        for i, s in enumerate(items):
            self.text(x, y + i * size * step, s, size, fill, weight, anchor)

    def line(self, x1, y1, x2, y2, color=GRID, w=1.5, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" '
                          f'stroke-width="{w}"{d}/>')

    def raw(self, s):
        self.parts.append(s)

    def head(self, title, sub):
        self.text(48, 62, title, 32, INK, 700)
        self.text(48, 96, sub, 20, MUTED)

    def save(self, name: str, alt: str):
        import resvg_py

        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{self.h}" viewBox="0 0 {W} {self.h}" '
               f'role="img" aria-label="{escape(alt, True)}">' + "".join(self.parts) + "</svg>\n")
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / f"{name}.svg").write_text(svg, encoding="utf-8", newline="\n")
        (OUT / f"{name}.png").write_bytes(bytes(resvg_py.svg_to_bytes(svg_string=svg, zoom=2)))
        print(name, f"{W}x{self.h}")


def pill(c, x, y, s, color, w=112):
    c.rect(x, y, w, 40, color, 20)
    c.text(x + w / 2, y + 27, s, 20, "#FFFFFF", 700, "middle")


def tick(c, cx, cy, r=15):
    c.raw(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{GREEN}"/><path d="M{cx - 7},{cy} l5,6 l9,-11" fill="none" '
          f'stroke="#FFFFFF" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>')


def hero(new, old):
    c = Svg(520, DARK, DARK)
    c.raw('<defs><linearGradient id="m" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#C9D2D9"/>'
          '<stop offset="0.45" stop-color="#8D9AA5"/><stop offset="1" stop-color="#B9C3CB"/></linearGradient></defs>')
    c.lines(56, 98, ["VIN, HIN and", "serial plate reader"], 52, "#FFFFFF", 700, 1.18)
    c.lines(56, 212, ["One photo in. The identifier out,", "with proof or an honest “not sure”."], 25, "#C9D2DA")
    x, y, w, h = 660, 50, 484, 228
    c.rect(x, y, w, h, "url(#m)", 16, "#E6EBEF")
    for cx, cy in ((x + 24, y + 24), (x + w - 24, y + 24), (x + 24, y + h - 24), (x + w - 24, y + h - 24)):
        c.raw(f'<circle cx="{cx}" cy="{cy}" r="9" fill="#5E6B76"/><path d="M{cx - 5},{cy} h10" stroke="#C9D2D9" '
              'stroke-width="2.4"/>')
    c.text(x + w / 2, y + 62, "VEHICLE IDENTIFICATION NUMBER", 18, "#38444E", 700, "middle")
    mono = "Consolas, Courier New, monospace"
    c.text(x + w / 2, y + 121.5, "MH1JF5121BK495620", 43, "#E9EEF2", 700, "middle", mono)
    c.text(x + w / 2, y + 120, "MH1JF5121BK495620", 43, "#1C262E", 700, "middle", mono)
    pill(c, x + 116, y + 154, "ok", GREEN, 76)
    c.text(x + 206, y + 181, "check digit valid", 20, "#26313A", 600)
    stats = [(f"{old['p50'] / new['p50']:.0f}x", "faster"), (f"{old['rss'] / new['rss']:.0f}x", "less memory"),
             (f"{old['cost'] / new['cost']:.0f}x", "cheaper"),
             (f"{old['exact']:.0f}% → {new['exact']:.0f}%", "read exactly right"),
             (f"{old['cwrong'] / new['cwrong']:.0f}x", "fewer confident mistakes")]
    xs = (56, 206, 392, 546, 866)
    c.line(56, 326, W - 56, 326, "#3B4A56")
    for (big, small), sx in zip(stats, xs):
        c.text(sx, 392, big, 46, AMBER, 700)
        c.text(sx, 426, small, 21, "#FFFFFF", 600)
    c.text(56, 480, "Against the RapidOCR reader that the task started from: same photos, same 3,008 MB Lambda size, "
           "in a local copy of Lambda.", 18, "#9FADB9")
    c.save("hero", "Plate reader: 6x faster, 18x less memory, 4x cheaper than the first baseline")


def limits(new):
    c = Svg(430)
    c.head("Every hard limit of the task is met, with room to spare", "Measured at 3,008 MB, the size that the task names")
    rows = [("Image size", new["pkg"], 10240, f"{new['pkg']:.0f} MB", "limit 10 GB"),
            ("Peak memory", new["rss"], 3072, f"{new['rss']:.0f} MB", "limit 3 GB"),
            ("Slowest of 516 photos", slowest(), 5, f"{slowest():.1f} s", "limit 5 s"),
            ("Typical photo (median)", new["p50"] / 1000, 5, f"{new['p50'] / 1000:.2f} s", "limit 5 s")]
    x0, full = 330, 610
    for i, (name, value, limit, label, lim) in enumerate(rows):
        y = 136 + i * 70
        c.text(48, y + 27, name, 22, INK, 600)
        c.rect(x0, y, full, 38, PALE, 6)
        w = max(full * value / limit, 8)
        c.bar(x0, y, w, 38, AMBER)
        inside = w > 300
        c.text(x0 + w + (-14 if inside else 14), y + 27, label, 22, INK, 700, "end" if inside else "start")
        c.text(x0 + full + 20, y + 27, lim, 20, MUTED)
        tick(c, 1130, y + 19)
    c.save("limits", "Image size, memory and time are all below the limits of the task")


def accuracy(b):
    names = [("standin-fc-pc-reader-3008", "My first reader (Python)"), ("standin-fc-cand-7cfa5350-3008", "Final reader (Rust)"),
             ("standin-fc-paddle-3008", "PaddleOCR 3.8"), ("standin-fc-rapid-v4-3008", "RapidOCR, PP-OCRv4 (start)"),
             ("standin-fc-rapid-3008", "RapidOCR, default"), ("bench-api-default", "An HTTP OCR service"),
             ("standin-fc-doctr-3008", "docTR"), ("standin-fc-easyocr-3008", "EasyOCR"), ("standin-fc-tesseract-3008", "Tesseract 5.5")]
    c = Svg(610)
    c.head("Both readers of this project read far more plates than anything else",
           "Plates read exactly right, 156 test photos, every reader at 3,008 MB")
    x0, full = 350, 700
    for i, (key, name) in enumerate(names):
        y, v = 130 + i * 48, b[key]["exact"]
        mine = i < 2
        c.text(x0 - 18, y + 24, name, 21, INK, 700 if mine else 400, "end")
        c.bar(x0, y, full * v / 80, 34, AMBER if mine else GRAY)
        c.text(x0 + full * v / 80 + 12, y + 24, f"{v:.1f}%", 21, INK, 700 if mine else 400)
    c.text(48, 584, "The two amber bars are one photo apart, a tie. At 768 MB the final reader reads "
           f"{b['standin-fc-cand-7cfa5350-768']['exact']:.1f}%.", 19, MUTED)
    c.save("accuracy", "Exact reads: this project's readers 70%, PaddleOCR 58%, RapidOCR 53%, others lower")


def progress(b):
    start, first, final = (b[k] for k in ("standin-fc-rapid-v4-3008", "standin-fc-pc-reader-3008", "standin-fc-cand-7cfa5350-3008"))
    c = Svg(660)
    c.head("From the first baseline to the final reader", "Same photos, same 3,008 MB. Each panel has its own scale.")
    for i, (name, color) in enumerate((("Start: RapidOCR", GRAY), ("My first reader (Python)", SLATE), ("Final reader (Rust)", AMBER))):
        lx = (48, 260, 550)[i]
        c.rect(lx, 122, 20, 20, color, 4)
        c.text(lx + 30, 139, name, 20, INK, 600)
    panels = [("Read exactly right", "exact", "{:.1f}%", 1, "higher is better"), ("Said “ok” but was wrong", "cwrong", "{:.1f}%", 1, "lower is better"),
              ("Median time for a photo", "p50", "{:.2f} s", 1000, "lower is better"), ("Peak memory", "rss", "{:,.0f} MB", 1, "lower is better"),
              ("Cost for 1,000 photos", "cost", "${:.3f}", 1, "lower is better"), ("Cold start", "init", "{:.1f} s", 1000, "lower is better")]
    for i, (title, key, fmt, div, better) in enumerate(panels):
        px, py = 48 + (i % 3) * 376, 172 + (i // 3) * 238
        c.rect(px, py, 352, 218, PALE, 14)
        c.text(px + 20, py + 36, title, 21, INK, 700)
        c.text(px + 20, py + 62, better, 17, MUTED)
        top = max(r[key] for r in (start, first, final))
        for j, (r, color) in enumerate(((start, GRAY), (first, SLATE), (final, AMBER))):
            y, w = py + 80 + j * 42, max(190 * r[key] / top, 6)
            c.bar(px + 20, y, w, 32, color)
            c.text(px + 20 + w + 10, y + 23, fmt.format(r[key] / div), 20, INK, 700 if j == 2 else 400)
    c.save("progress", "Six measures for the first baseline, the first reader and the final reader")


def memory(b):
    runs = sorted((r for k, r in b.items() if "cand-7cfa5350" in k), key=lambda r: r["mem"])
    c = Svg(560)
    c.head("One engine for every Lambda size, from 128 MB up", f"Median seconds for a photo at {len(runs)} memory sizes, in a local copy of Lambda")
    base, x0, step, high = 486, 62, 78, 320
    c.line(48, base, W - 48, base, "#9AA7B2")
    for i, r in enumerate(runs):
        x, h, best = x0 + i * step, high * r["p50"] / runs[0]["p50"], r["mem"] == 1769
        c.raw(f'<path d="M{x},{base} v-{h - 4:.1f} q0,-4 4,-4 h48 q4,0 4,4 v{h - 4:.1f} Z" fill="{AMBER if best else SLATE}"/>')
        c.text(x + 28, base - h - 12, f"{r['p50'] / 1000:.2f}", 20, INK, 700 if best else 400, "middle")
        c.text(x + 28, base + 30, f"{r['mem']:,.0f}", 18, INK if best else MUTED, 700 if best else 400, "middle")
    c.text(W - 48, base + 58, "Lambda memory in MB", 17, MUTED, 400, "end")
    c.rect(560, 150, 580, 122, PALE_AMBER, 14)
    c.text(584, 190, "Recommended: 1,769 MB", 24, INK, 700)
    c.lines(584, 221, ["Every photo under 5 seconds (slowest 3.6 s),", "133 MB used, $0.025 for 1,000 photos."], 20, INK)
    c.save("memory", "Median time falls from 6.06 s at 128 MB to 0.34 s at 3,008 MB; 1,769 MB is recommended")


def robustness(v):
    rows = [("No change", "none", "0"), ("Shrunk to 640 px", "downscale", "640"), ("Very low contrast (x0.3)", "contrast", "0.3"),
            ("Grayscale", "grayscale", "-"), ("Dark photo (x0.4)", "brightness", "0.4"), ("JPEG quality 40", "jpeg", "40"),
            ("Shadow band (70%)", "shadow", "0.7"), ("Tilted 15 degrees", "tilt", "15"), ("Glare on the text", "glare", "0.15"),
            ("Strong blur", "gaussian_blur", "3"), ("Heavy noise", "noise", "35"), ("Overexposed (x2)", "brightness", "2.0"),
            ("Motion blur (1%)", "motion_blur", "0.01"), ("10% of the text covered", "occlusion", "0.1"), ("Upside down", "rotate", "180")]
    values = []
    for name, t, s in rows:
        hit = [x for (kt, ks), x in v.items() if kt.replace(" ", "_").lower() == t
               and (s == "-" or ks == s or (_num(ks) is not None and _num(ks) == _num(s)))]
        assert len(hit) == 1, (name, t, s, hit)
        values.append((name, hit[0]))
    ref = values[0][1]
    c = Svg(730)
    c.head("What a bad photo does to it", "Exact reads on 157 test photos after each change. In total, 12,214 altered copies were read.")
    x0, full = 340, 780
    for i, (name, x) in enumerate(values):
        y, holds = 128 + i * 36, ref - x < 6
        c.text(x0 - 18, y + 20, name, 20, INK, 400, "end")
        c.bar(x0, y, full * x / 80, 26, AMBER if holds else GRAY)
        c.text(1140, y + 20, f"{x:.1f}%", 20, INK, 600, "end")
    c.line(x0 + full * ref / 80, 118, x0 + full * ref / 80, 668, INK, 2, "5 5")
    for lx, color, s in ((48, AMBER, "Holds (within 6 points of the unchanged photo)"), (560, GRAY, "Loses accuracy: a clear limit, now measured")):
        c.rect(lx, 688, 20, 20, color, 4)
        c.text(lx + 30, 705, s, 19, INK)
    c.save("robustness", "Exact reads hold for shadow, tilt, contrast and JPEG; they fall for motion blur, covered text and upside-down photos")


def _num(s):
    try:
        return float(s)
    except ValueError:
        return None


def pipeline():
    c = Svg(400)
    c.head("How it reads a plate", "The rules in step 3 turn text into proof. That is what keeps confident mistakes rare.")
    steps = [("1", "Find", ["the lines of text", "on the photo"]), ("2", "Read", ["the characters", "on each line"]),
             ("3", "Check", ["VIN check digit,", "maker codes, HIN", "format, label words"]), ("4", "Look again", ["at a higher", "resolution, when the", "answer is weak"])]
    for i, (n, name, body) in enumerate(steps):
        x = 48 + i * 224
        c.rect(x, 130, 196, 222, PALE_AMBER if n == "3" else PALE, 16)
        c.raw(f'<circle cx="{x + 38}" cy="170" r="21" fill="{AMBER}"/>')
        c.text(x + 38, 178, n, 22, INK, 700, "middle")
        c.text(x + 18, 230, name, 26, INK, 700)
        c.lines(x + 18, 264, body, 19, MUTED)
        c.raw(f'<path d="M{x + 203},232 l14,9 l-14,9 Z" fill="{SLATE}"/>')
    for i, (s, color, body) in enumerate((("ok", GREEN, "there is proof"), ("review", "#B87414", "a person looks"), ("retake", RED, "take a new photo"))):
        y = 132 + i * 78
        pill(c, 946, y, s, color)
        c.text(946, y + 63, body, 19, MUTED)
    c.save("pipeline", "Four steps: find, read, check, look again. Then the status ok, review or retake.")


def work():
    c = Svg(300)
    c.head("The work in numbers", "What stands behind the results")
    items = [("516", ["photos labelled", "and tagged"]), ("339", ["openly licensed", "web photos"]), ("9", ["readers on the", "same photos"]),
             ("14", ["memory sizes", "measured"]), ("12,214", ["altered copies", "read"]), ("342", ["automatic checks", "of the results"])]
    for i, (big, small) in enumerate(items):
        x = 48 + i * 186
        c.rect(x, 124, 172, 146, PALE, 14)
        c.text(x + 16, 180, big, 42, "#A9680F", 700)
        c.lines(x + 16, 214, small, 18, INK, 400)
    c.save("work", "516 photos, 339 openly licensed, 9 readers, 14 memory sizes, 12,214 altered copies, 342 checks")


def main() -> None:
    b = scoreboard()
    new, old = b["standin-fc-cand-7cfa5350-3008"], b["standin-fc-rapid-v4-3008"]
    hero(new, old)
    limits(new)
    work()
    accuracy(b)
    progress(b)
    memory(b)
    robustness(curves())
    pipeline()


if __name__ == "__main__":
    main()
