import {mkdir,mkdtemp,rm,stat,copyFile} from 'node:fs/promises';
import {join,resolve} from 'node:path';
import {tmpdir} from 'node:os';
import {execFileSync} from 'node:child_process';
import {parseArgs} from 'node:util';
import sharp from 'sharp';
import config from '../site.config.mjs';
import {withBrowser} from './preview.mjs';
const {values,positionals:[mode]}=parseArgs({options:{out:{type:'string'}},allowPositionals:true});
if(!['card','stills','sheet'].includes(mode))throw Error('Choose card, stills or sheet');
const dir=resolve(values.out??(mode==='card'?'reports/card':mode==='sheet'?'reports':'public'));
await mkdir(dir,{recursive:true});
const {film}=config;
await withBrowser(async(origin,browser)=>{
  const page=await browser.newPage({viewport:{width:1200,height:750},deviceScaleFactor:1});
  await page.goto(origin+'/?film=0');
  await page.waitForFunction(()=>window.__film);
  if(mode==='sheet'){
    // Capture the live composition before applying the isolated-art rules below.
    const moments=[0,2.4,4.8,6.3,9.5,11.8,14.5,16.8,18.1,20.5,23.2,27.7];
    for(const [name,width,height,thumbWidth] of [['desktop',1440,900,360],['phone',390,844,195]]){
      await page.setViewportSize({width,height});
      await page.evaluate(()=>document.fonts.ready);
      const thumbHeight=Math.round(height*thumbWidth/width);
      const tiles=[];
      for(const [index,t] of moments.entries()){
        await page.evaluate(async time=>{
          await window.__film.seek(time);
          if(document.querySelector('#film').dataset.tier!=='scene') throw Error('Expected software WebGL scene');
        },t);
        tiles.push({input:await sharp(await page.screenshot()).resize(thumbWidth,thumbHeight).png().toBuffer(),
          left:index%4*thumbWidth,top:Math.floor(index/4)*thumbHeight});
      }
      await sharp({create:{width:4*thumbWidth,height:3*thumbHeight,channels:3,background:'#172023'}})
        .composite(tiles).png().toFile(join(dir,'film-'+name+'-12.png'));
    }
  }
  await page.locator('.film-art').evaluate((el, standalone) => {
    el.dataset.standalone = String(standalone);
  }, mode !== 'stills');
  await page.evaluate(() => {
    // A constructed stylesheet keeps the page's CSP in effect.
    const styles = new CSSStyleSheet();
    styles.replaceSync(`
      .film-poster, .film-stills, .film-screen::before,
      .film-copy, .mast[data-film-header], .transport {
        visibility: hidden !important;
      }
    `);
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, styles];
  });
  // Place any scene layers inside .film-art and update them from seek().
  const art = page.locator(film.capture ?? '.film-art');
  await art.evaluate(el => {
    Object.assign(el.style, {
      position: 'fixed', inset: '0', width: '100vw', height: '100vh', zIndex: '20',
      boxSizing: 'border-box', margin: '0', minWidth: '0', minHeight: '0',
      maxWidth: 'none', maxHeight: 'none',
    });
    if (getComputedStyle(el).backgroundColor === 'rgba(0, 0, 0, 0)') {
      el.style.backgroundColor = 'var(--film-ground)';
    }
    el.parentElement.style.isolation = 'auto';
  });
  async function size(width,height){await page.setViewportSize({width,height});await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))))}
  async function frame(t){
    await page.evaluate(async t=>{await window.__film.seek(t);if(document.querySelector('#film').dataset.tier!=='scene')throw Error('Capture requires the real scene')},t);
    return art.screenshot({timeout:20000});
  }
  if(mode==='stills'){
    await mkdir(join(dir,'film'),{recursive:true});
    async function save(t,w,h,path){
      await size(w,h);
      const dest=join(dir,path);await sharp(await frame(t)).toFile(dest);
      if(dir===resolve('public')){await mkdir('dist/film',{recursive:true});await copyFile(dest,join('dist',path))}
    }
    for(const c of [...film.chapters,...film.openingStills]){
      const t=config.film.stills[c.id] ?? c.start;
      await save(t,1440,900,'film/'+c.id+'.webp');
      await save(t,480,960,'film/'+c.id+'-portrait.webp');
    }
    await save(film.poster.wide,1440,900,'film/wide.webp');await save(film.poster.tall,480,960,'film/tall.webp');
    await save(film.poster.og,1200,630,'og.png');
  }else if(mode==='sheet'){
    await size(1600,1000);
    await sharp(await frame(3.8)).jpeg({quality:90}).toFile(join(dir,'style-2.jpg'));
    await size(480,300);
    const tiles=[];
    const moments=[0,1.25,2.45,4.4,6,9.5,11.5,14,18.1,20,23,27.7];
    for(const [i,t] of moments.entries())tiles.push({input:await sharp(await frame(t)).resize(240,150).png().toBuffer(),left:i%4*240,top:Math.floor(i/4)*150});
    await sharp({create:{width:960,height:450,channels:3,background:'#172420'}}).composite(tiles).png().toFile(join(dir,'film-sheet.png'));
  }else{
    const {start,length}=film.loop;
    if(!(length>=6 && length<=8))throw Error('Card loop must last 6 to 8 seconds');
    await size(1600,1000);
    await sharp(await frame(film.poster.card)).webp({quality:83}).toFile(join(dir,'poster.webp'));
    await size(960,600);
    const temp=await mkdtemp(join(tmpdir(),'film-frames-'));
    const fps=24;
    try{
      for(let i=0;i<Math.round(length*fps);i++)await sharp(await frame(start + 3.4*(.5-.5*Math.cos(2*Math.PI*i/(length*fps))))).png().toFile(join(temp,String(i).padStart(4,'0')+'.png'));
      const input=['-y','-loglevel','error','-framerate',String(fps),'-i',join(temp,'%04d.png'),'-an'];
      async function encode(name, limit, steps) {
        const path = join(dir, name);
        for (const options of steps) {
          execFileSync('ffmpeg', [...input, ...options, path]);
          const { size } = await stat(path);
          console.log(name, size);
          if (size < limit) return;
        }
        throw Error(name + ' exceeds its size limit');
      }
      const bitrate = Math.floor((1800000 * 8) / length);
      await encode('loop.mp4', 2000000, [20, 24, 28, 32].map((crf, step) => {
        const rate = Math.floor(bitrate * 0.8 ** step);
        return [
          '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
          '-crf', String(crf), '-maxrate', String(rate), '-bufsize', String(Math.floor(rate / 2)),
        ];
      }));
      await encode('loop.webp', 2500000, [65, 55, 45, 35].map((quality) => [
        '-vf', 'fps=12,scale=480:300', '-c:v', 'libwebp_anim',
        '-quality', String(quality), '-loop', '0',
      ]));
      const { size } = await stat(join(dir, 'poster.webp'));
      console.log('poster.webp', size);
      if (size >= 300000) throw Error('poster.webp exceeds its size limit');
      await copyFile(new URL('../src/data/card.json',import.meta.url),join(dir,'card.json'));
    }finally{await rm(temp,{recursive:true,force:true})}
  }
},['--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']);
