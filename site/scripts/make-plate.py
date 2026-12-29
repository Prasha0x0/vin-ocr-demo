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
stamp = mask()
digits = ImageDraw.Draw(stamp)
for i, letter in enumerate("0NP7T4KA3R1000017"):
    digits.text((143 + i * 82, 300), letter, anchor="mm", font=font(111, True), fill=255)
letters = np.asarray(stamp) / 255
relief = -5 * gaussian_filter(letters, 2) - np.asarray(ink) / 255.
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
