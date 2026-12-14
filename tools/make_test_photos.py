#!/usr/bin/env python3
"""Make a small set of synthetic VIN plate photos with known answers, for smoke tests that need
no real data: clean, blurry, dark, rotated, glare, a European VIN (no check digit), a boat hull
number (HIN, 12 characters), at 2400 px plus 512 and 256 px copies.

  python tools/make_test_photos.py data/synthetic
writes data/synthetic/*.jpg|png and data/synthetic/labels.csv in the specification's ground-truth format
(file,text,kind,confidence,checked_by,note); checked_by is "synthetic (generated)", which the
scoreboard never counts as a person.
"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = ['DejaVuSansMono.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf', 'cour.ttf', 'Courier New.ttf',
         '/System/Library/Fonts/Menlo.ttc', '/Library/Fonts/Courier New.ttf']


def font(size):
    for f in FONTS:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def plate(vin, header='VEHICLE IDENTIFICATION NUMBER', size=(2400, 1600)):
    rng = np.random.default_rng(1)
    bg = rng.normal(170, 12, (size[1], size[0], 3)).clip(0, 255).astype(np.uint8)
    im = Image.fromarray(bg).filter(ImageFilter.GaussianBlur(1))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((200, 400, 2200, 1200), 40, fill=(205, 205, 200), outline=(60, 60, 60), width=8)
    d.text((300, 480), header, font=font(70), fill=(30, 30, 30))
    d.text((300, 700), vin, font=font(140), fill=(15, 15, 15))
    d.text((300, 1000), 'MFD BY ACME MOTOR CO 07/24', font=font(60), fill=(40, 40, 40))
    return im


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('out', nargs='?', default='data/synthetic', help='output folder (default data/synthetic)')
    out = Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    us, eu = '1HGCM82633A004352', 'WVWZZZ1JZXW000001'  # check digit valid / European, no check digit
    rows = []
    p = plate(us)
    p.save(out / 'clean.jpg', quality=92); rows.append(('clean.jpg', us, 'vin'))
    p.filter(ImageFilter.GaussianBlur(9)).save(out / 'blurry.jpg', quality=92); rows.append(('blurry.jpg', us, 'vin'))
    Image.eval(p, lambda v: int(v * 0.22)).save(out / 'dark.jpg', quality=92); rows.append(('dark.jpg', us, 'vin'))
    p.rotate(90, expand=True).save(out / 'rotated90.jpg', quality=92); rows.append(('rotated90.jpg', us, 'vin'))
    g = p.copy()
    ImageDraw.Draw(g).ellipse((900, 550, 1700, 1050), fill=(255, 255, 255))
    g.filter(ImageFilter.GaussianBlur(4)).save(out / 'glare.jpg', quality=92); rows.append(('glare.jpg', us, 'vin'))
    plate(eu).save(out / 'euro_vin.jpg', quality=92); rows.append(('euro_vin.jpg', eu, 'vin'))
    plate('HIN ABC12345D404', header='HULL IDENTIFICATION NUMBER').save(out / 'hull_hin.png'); rows.append(('hull_hin.png', 'ABC12345D404', 'hin'))
    for side in (512, 256):
        s = p.copy()
        s.thumbnail((side, side))
        s.save(out / f'clean_{side}.jpg', quality=92); rows.append((f'clean_{side}.jpg', us, 'vin'))
    with open(out / 'labels.csv', 'w', encoding='utf-8', newline='\n') as f:
        f.write('file,text,kind,confidence,checked_by,note\n'
                + ''.join(f'{a},{b},{c},high,synthetic (generated),made by tools/make_test_photos.py\n' for a, b, c in rows))
    print(f'{len(rows)} photos and labels.csv in {out}')


if __name__ == '__main__':
    main()
