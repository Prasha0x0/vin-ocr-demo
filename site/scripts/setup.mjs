import { readFile, writeFile } from 'node:fs/promises';
import config from '../site.config.mjs';
const { domain, worker, slug, name, description, palette, accent, classes, fonts } = config;
if (domain.replaceAll('.', '-') !== worker) throw Error('Worker must match domain');
if (!/^[a-z0-9]+(-[a-z0-9]+)*$/.test(slug)) throw Error('Invalid package slug');
const { chapters, duration } = config.film;
if (!(duration > 0 && chapters[0]?.start === 0) || chapters.some((c,i) => !/^[a-z0-9-]+$/.test(c.id) || !(c.start < duration) || i && !(c.start > chapters[i-1].start)) || new Set(chapters.map(c=>c.id)).size !== chapters.length) throw Error('Invalid chapter sequence');
const json = value => JSON.stringify(value, null, 2) + '\n';
const pkg = JSON.parse(await readFile('package.json'));
pkg.name = slug;
pkg.license = config.licence;
const lock = JSON.parse(await readFile('package-lock.json'));
lock.name = lock.packages[''].name = slug;
lock.packages[''].license = config.licence;
const theme = (await readFile('scripts/theme-init.template.js','utf8')).replaceAll('SITE_KEY',slug).replace('DARK_COLOR',palette.dark.paper).replace('LIGHT_COLOR',palette.light.paper);
const tokens = Object.keys(palette.light).map(key => '--'+key+': light-dark('+palette.light[key]+', '+palette.dark[key]+');');
tokens.push('--accent: light-dark('+accent.light+', '+accent.dark+');', '--font: '+fonts.body+';', '--display: '+fonts.display+';', ...classes.map((c,i) => '--class-'+(i+1)+': '+c+';'));
const files = {
  'package.json': json(pkg), 'package-lock.json': json(lock),
  'wrangler.toml': `name = "${worker}"
compatibility_date = "2026-12-10"
workers_dev = false
preview_urls = false
routes = [{ pattern = "${domain}", custom_domain = true }]

[assets]
directory = "./dist"
not_found_handling = "404-page"
html_handling = "auto-trailing-slash"
`,
  'public/robots.txt': 'User-agent: *\nAllow: /\nSitemap: https://'+domain+'/sitemap.xml\n',
  'public/theme-init.js': theme,
  'public/site.webmanifest': json({name, short_name:name, description, start_url:'/', display:'browser', theme_color:palette.light.paper, icons:[{src:'/favicon.svg',sizes:'any',type:'image/svg+xml'}]}),
  'src/styles/tokens.css': ':root {\n  color-scheme: light dark;\n  '+tokens.join('\n  ')+'\n}\n',
};
for (const [path,value] of Object.entries(files)) {
  if (await readFile(path,'utf8').catch(()=>null) === value) continue;
  if (process.argv.includes('--check')) { console.error('Run setup to update '+path); process.exitCode = 1; }
  else await writeFile(path,value);
}
