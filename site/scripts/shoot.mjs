import { mkdir } from 'node:fs/promises';
import { join } from 'node:path';
import { parseArgs } from 'node:util';
import sharp from 'sharp';
import { presets, routeName, routes, selected, site, themes, withBrowser } from './preview.mjs';

const { values } = parseArgs({ options: {
  route: { type: 'string' }, preset: { type: 'string' }, theme: { type: 'string' },
  steps: { type: 'string' },
} });
const steps = Number(values.steps ?? 0);
if (values.steps !== undefined && (!Number.isInteger(steps) || steps < 2 || steps > 60)) {
  throw Error('Choose 2 to 60 scroll steps, or omit --steps for full pages.');
}
const out = join(site, 'reports', 'shoot');
await mkdir(out, { recursive: true });
const tiles = [];

await withBrowser(async (origin, browser) => {
  for (const route of selected(values.route, routes, 'a route')) {
    for (const preset of selected(values.preset, Object.keys(presets), 'a preset')) {
      for (const theme of selected(values.theme, themes, 'a theme')) {
        if (!values.route && !values.theme) {
          // Eight views cover every route, both themes and both viewport sizes.
          if (theme !== (preset === 'desktop' ? 'light' : 'dark')) continue;
          if ((route === '/about/' && preset === 'mobile') || (route === '/404' && preset === 'desktop')) continue;
        }
        const page = await browser.newPage({ viewport: presets[preset], colorScheme: theme });
        try {
          await page.goto(origin + route);
          await page.evaluate(async () => {
            for (const image of document.images) image.loading = 'eager';
            await Promise.all([...document.images].map(async img => {
              const source = img.currentSrc || img.getAttribute('src');
              if (!source) return;
              try {
                await img.decode();
              } catch {
                throw Error(`Could not decode image: ${img.currentSrc || source}`);
              }
            }));
            await document.fonts.ready;
          });
          for (let index = 0; index < (steps || 1); index++) {
            if (steps) {
              await page.evaluate(fraction => scrollTo({
                top: (document.documentElement.scrollHeight - innerHeight) * fraction, behavior: 'instant',
              }), index / (steps - 1));
              await page.waitForTimeout(550);
            }
            const name = [routeName(route), preset, theme, steps ? index + 1 : 'full'].join('-');
            const png = await page.screenshot();
            if (route === '/' && preset === 'desktop' && theme === 'light' && !steps) {
              await sharp(png).resize({width:1200}).webp({quality:86}).toFile(join(out, 'opening.webp'));
            }
            const thumb = await sharp(png).resize(360, 310, {
              fit: 'contain', background: '#efe8d8',
            }).png().toBuffer();
            const caption = Buffer.from(`<svg width="360" height="28"><rect width="360" height="28" fill="#fffdf7"/><text x="8" y="19" fill="#1f2a33" font-family="sans-serif" font-size="13">${name}</text></svg>`);
            tiles.push(await sharp({ create: { width: 360, height: 338, channels: 3, background: '#fffdf7' } })
              .composite([{ input: thumb, top: 0, left: 0 }, { input: caption, top: 310, left: 0 }])
              .png().toBuffer());
          }
        } finally { await page.close(); }
      }
    }
  }
});
for (let start = 0; start < tiles.length; start += 32) {
  const part = tiles.slice(start, start + 32);
  const cols = Math.min(part.length, 4);
  await sharp({ create: { width: cols * 360, height: Math.ceil(part.length / cols) * 338,
    channels: 3, background: '#efe8d8' } })
    .composite(part.map((input, i) => ({ input, left: i % cols * 360, top: Math.floor(i / cols) * 338 })))
    .png().toFile(join(out, `pages-sheet.png`));
}
console.log(out);
