// Writes dist/licenses.txt: the copyright notices and full licence texts of the fonts and libraries that the built pages carry.
// use: npm run build (it runs this script)
import { readFile, writeFile } from 'node:fs/promises';

const parts = [
  ['Newsreader (font, subset)', '@fontsource-variable/newsreader'],
  ['Manrope (font, subset)', '@fontsource-variable/manrope'],
  ['Tiro Devanagari Hindi (font, subset)', '@fontsource/tiro-devanagari-hindi'],
  ['three.js', 'three'],
];
let out = '';
for (const [name, pkg] of parts) {
  const { version } = JSON.parse(await readFile(`node_modules/${pkg}/package.json`, 'utf8'));
  const licence = (await readFile(`node_modules/${pkg}/LICENSE`, 'utf8')).trim();
  if (!/copyright/i.test(licence)) throw new Error(`${pkg}: the licence file has no copyright notice`);
  out += `${name}\n${pkg} ${version}\n${'='.repeat(72)}\n\n${licence}\n\n\n`;
}
await writeFile('dist/licenses.txt', out);
console.log(`dist/licenses.txt: ${parts.length} notices`);
