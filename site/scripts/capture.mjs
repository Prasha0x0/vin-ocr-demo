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
  const art=page.locator('.film-art');
  await art.evaluate((el,standalone)=>{
    el.dataset.standalone=String(standalone);
    Object.assign(el.style,{position:'fixed',inset:'0',height:'100vh',width:'100vw',zIndex:'20',minHeight:'0'});
    el.parentElement.style.isolation='auto';
  },mode!=='stills');
  async function size(width,height){await page.setViewportSize({width,height});await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))))}
  async function frame(t){
    await page.evaluate(async t=>{await window.__film.seek(t);if(document.querySelector('#film').dataset.tier!=='scene')throw Error('Capture requires the real scene')},t);
    return page.locator('.film-art canvas').screenshot({timeout:10000});
  }
  if(mode==='stills'){
    await mkdir(join(dir,'film'),{recursive:true});
    async function save(t,w,h,path){
      await size(w,h);
      const dest=join(dir,path);await sharp(await frame(t)).toFile(dest);
      if(dir===resolve('public')){await mkdir('dist/film',{recursive:true});await copyFile(dest,join('dist',path))}
    }
    for(const c of film.chapters){
      const t=config.film.stills[c.id] ?? c.start;
      await save(t,1440,900,'film/'+c.id+'.webp');
      await save(t,480,960,'film/'+c.id+'-portrait.webp');
    }
    await save(film.poster.wide,1440,900,'film/wide.webp');await save(film.poster.tall,480,960,'film/tall.webp');
    await save(film.poster.og,1200,630,'og.png');
  }else if(mode==='sheet'){
    await size(480,300);
    const tiles=[];
    for(let i=0;i<12;i++)tiles.push({input:await sharp(await frame(film.duration*i/12)).resize(240,150).png().toBuffer(),left:i%4*240,top:Math.floor(i/4)*150});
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
      execFileSync('ffmpeg',[...input,'-c:v','libx264','-pix_fmt','yuv420p','-movflags','+faststart',join(dir,'loop.mp4')]);
      execFileSync('ffmpeg',[...input,'-vf','fps=12,scale=480:300','-c:v','libwebp_anim','-quality','65','-loop','0',join(dir,'loop.webp')]);
      for(const [name,max] of [['poster.webp',300000],['loop.mp4',2000000],['loop.webp',2500000]]){
        const {size}=await stat(join(dir,name));console.log(name,size);if(size>=max)throw Error(name+' exceeds its size limit');
      }
      await copyFile(new URL('../src/data/card.json',import.meta.url),join(dir,'card.json'));
    }finally{await rm(temp,{recursive:true,force:true})}
  }
},['--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']);
