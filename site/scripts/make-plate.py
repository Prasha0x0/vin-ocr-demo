"""Make the invented specimen and its relief texture. Requires Pillow, numpy and scipy."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import numpy as np
from scipy.ndimage import gaussian_filter, gaussian_filter1d

out = Path(__file__).resolve().parents[1] / "src/data"
width, height = 1600, 660
y, x = np.mgrid[:height, :width]
rng = np.random.default_rng(17)
def font(size, bold=False):
    return ImageFont.truetype("DejaVuSansMono" + ("-Bold" if bold else "") + ".ttf", size)

def mask():
    return Image.new("L", (width, height))

ink = mask()
draw = ImageDraw.Draw(ink)
draw.text((108, 70), "IDENTIFICATION  /  VIN", font=font(43, True), fill=240)
draw.text((110, 490), "INVENTED SPECIMEN", font=font(32, True), fill=255)
draw.line((110, 161, 1490, 161), fill=230, width=3)
draw.line((110, 450, 1490, 450), fill=230, width=3)
# Centre lines of the eleven steel punches used for this specimen. Units are
# drawing units at the final image resolution. Curved bowls have eased corners;
# the zero has one uninterrupted counter.
dies = {
    "0": [[(22,4),(34,4),(43,9),(48,20),(48,75),(44,86),(34,92),(21,92),(11,86),(7,75),(7,21),(11,10),(22,4)]],
    "N": [[(7,92),(7,4),(48,92),(48,4)]],
    "P": [[(8,92),(8,4),(33,4),(43,9),(48,18),(48,34),(43,44),(33,49),(8,49)]],
    "7": [[(5,4),(50,4),(21,92)]],
    "T": [[(4,4),(51,4)],[(28,4),(28,92)]],
    "4": [[(41,92),(41,4),(4,66),(52,66)]],
    "K": [[(8,4),(8,92)],[(48,4),(9,54)],[(25,34),(50,92)]],
    "A": [[(4,92),(25,4),(30,4),(51,92)],[(12,62),(43,62)]],
    "3": [[(7,15),(14,7),(25,4),(36,5),(45,12),(48,24),(45,36),(37,44),(24,47),(37,50),(46,58),(49,70),(46,82),(37,90),(25,92),(14,89),(6,80)]],
    "R": [[(8,92),(8,4),(32,4),(43,9),(48,19),(48,33),(43,43),(32,49),(8,49)],[(27,49),(50,92)]],
    "1": [[(11,20),(28,4),(28,92)],[(10,92),(46,92)]],
}
def strike(letter, angle):
    scale = 3
    tile = Image.new("L", (80*scale, 120*scale))
    pen = ImageDraw.Draw(tile)
    for stroke in dies[letter]:
        points = [((x+12)*scale,(y+12)*scale) for x,y in stroke]
        pen.line(points,fill=255,width=9*scale,joint="curve")
    tile = tile.rotate(angle, resample=Image.Resampling.BICUBIC)
    return tile.resize((80,120), Image.Resampling.LANCZOS)

stamp = mask()
depth = mask()
strikes = np.random.default_rng(256)
for i, letter in enumerate("0NP7T4KA3R1000017"):
    glyph = strike(letter, strikes.uniform(-1.7,1.7))
    x0 = 143+i*82-40+int(strikes.integers(-2,3))
    y0 = 240+int(strikes.integers(-3,4))
    stamp.paste(glyph,(x0,y0))
    depth.paste(int(strikes.integers(192,256)),(x0,y0,x0+80,y0+120),glyph)
letters = np.asarray(stamp) / 255
relief = -6.0 * gaussian_filter(np.asarray(depth)/255., 1.8) - np.asarray(ink)/255.
for cx in [53, width-53]:
    for cy in [49, height-49]:
        radius = np.hypot(x-cx,y-cy)
        relief += 10*np.sqrt(np.clip(1-(radius/22)**2,0,1)) - 3*np.exp(-((radius-22)/2)**2)
        relief -= 2.5*np.exp(-(radius/4)**2)
wear = mask()
wear_draw = ImageDraw.Draw(wear)
for _ in range(230):
    sx, sy = rng.uniform([0,0],[width,height])
    wear_draw.line((sx,sy,sx+rng.normal(24,35),sy+rng.normal(0,6)),fill=int(rng.uniform(30,150)),width=1)
relief -= np.asarray(wear) / 120
edge = np.minimum(np.minimum(x,width-x-1),np.minimum(y,height-y-1))
relief += 4*np.minimum(edge/6,1)
dy, dx = np.gradient(relief)
normal = np.stack((-dx*1.4,dy*1.4,np.ones_like(dx)),axis=-1)
normal /= np.linalg.norm(normal,axis=-1,keepdims=True)
Image.fromarray(np.uint8((normal+1)*127.5)).save(out/'relief.webp',lossless=True)
grain = rng.normal(size=x.shape)
brush = 24*gaussian_filter1d(grain,10,axis=1)+6*grain+2*rng.normal(size=(height,1))
across = (x+.58*y)/width
sheen = 87 + 84*np.exp(-((across-.33)/.23)**2) + 72*np.exp(-((across-.92)/.13)**2)
shade = sheen + brush - 102*letters - 85*np.asarray(ink,dtype=float)/255 - 74*dx - 96*dy
rgb = np.stack([shade*1.055+5,shade*1.025+4,shade*.96+5],axis=-1)
Image.fromarray(np.uint8(rgb.clip(6,254))).save(out/'plate.jpg',quality=91,subsampling=0)
