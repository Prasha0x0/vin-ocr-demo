import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {parseArgs} from 'node:util';
import {chromium} from 'playwright';
import AxeBuilder from '@axe-core/playwright';
import lighthouse from 'lighthouse';
import desktop from 'lighthouse/core/config/desktop-config.js';
import {launch} from 'chrome-launcher';
import {presets,routes,themes,routeName,withBrowser,withPreview} from './preview.mjs';
import config from '../site.config.mjs';

const {values}=parseArgs({options:{only:{type:'string'},route:{type:'string',default:'/'},preset:{type:'string',default:'desktop'}}});
const {route,preset}=values;
assert.ok(routes.includes(route),'Unknown route');
assert.ok(Object.hasOwn(presets,preset),'Choose desktop or mobile');
const parts=values.only?[values.only]:['axe','layout','scripts'];
assert.ok(parts.every(p=>['axe','layout','scripts','lighthouse'].includes(p)),'Unknown audit');
await mkdir('reports',{recursive:true});
const name=routeName(route)+'-'+preset;
async function report(type,value){await writeFile('reports/'+type+'-'+name+'.json',JSON.stringify(value,null,2)+'\n')}
async function assertMotion(page, label, pressed, playing) {
  const button = page.getByRole('button', { name: label, exact: true });
  await button.waitFor();
  assert.equal(await button.textContent(), 'Page motion');
  assert.equal(await button.getAttribute('title'), label);
  assert.equal(await button.getAttribute('aria-pressed'), String(pressed));
  assert.equal(await page.locator('html').getAttribute('data-still'), pressed ? '' : null);
  await page.getByRole('button', { name: playing ? 'Pause film' : 'Play film', exact: true }).waitFor();
  await page.locator('#film[data-tier="stills"]').waitFor();
  const input = page.locator('#film-time');
  const start = await input.inputValue();
  if (playing) {
    await page.waitForFunction(value => document.querySelector('#film-time').value !== value, start);
  } else {
    await page.waitForTimeout(150);
    assert.equal(await input.inputValue(), start);
  }
}
if(parts.includes('lighthouse')){
  assert.notEqual(route,'/404','Choose an indexable route');
  await withPreview(async origin=>{
    const chrome=await launch({chromePath:chromium.executablePath(),chromeFlags:['--headless','--disable-dev-shm-usage','--no-sandbox']});
    try{
      const gates={performance:90,accessibility:95,'best-practices':95,seo:95};
      const {lhr}=await lighthouse(origin+route,{port:chrome.port,hostname:'127.0.0.1',logLevel:'error',onlyCategories:Object.keys(gates),output:'json'},preset==='desktop'?desktop:undefined);
      await report('lighthouse',lhr);
      assert.ok(!lhr.runtimeError,lhr.runtimeError?.message);
      const scores=Object.fromEntries(Object.keys(gates).map(k=>[k,Math.round(100*lhr.categories[k].score)]));
      console.log(name,scores);
      for(const k of Object.keys(gates))assert.ok(scores[k]>=gates[k],k+' below target');
    }finally{await chrome.kill()}
  });
}else await withBrowser(async(origin,browser)=>{
  for(const theme of themes){
    const ctx=await browser.newContext({viewport:presets[preset],colorScheme:theme});
    try{
      const page=await ctx.newPage(),errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      page.on('console',m=>{if(m.type()==='error' && !m.text().includes('404 (Not Found)'))errors.push(m.text())});
      page.on('response',r=>{if(r.status()>=400 && !(route==='/404' && r.request().isNavigationRequest()))errors.push(r.status()+' '+r.url())});
      await page.addInitScript(()=>document.addEventListener('securitypolicyviolation',e=>console.error(e.violatedDirective+' '+e.blockedURI)));
      const response=await page.goto(origin+route);
      if(route!=='/404')assert.equal(response.status(),200);
      assert.match(response.headers()['content-security-policy']??'',/script-src 'self'/);
      await page.locator('main h1').waitFor();
      await page.evaluate(()=>document.fonts.ready);
      if(parts.includes('axe')){
        const {violations}=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']).analyze();
        if(violations.length)await report('axe-'+theme,violations);
        assert.deepEqual(violations.map(v=>v.id),[],name+' '+theme);
      }
      if(parts.includes('layout'))for(const [width,height] of preset==='desktop'?[[768,900],[1280,900]]:[[320,640],[375,812],[667,375]]){
        await page.setViewportSize({width,height});
        if(route==='/'){
          const geometry=await page.evaluate(()=>{
            const bounds=selector=>document.querySelector(selector).getBoundingClientRect();
            const art=bounds('.film-art'), title=bounds('.film-heading'), cue=bounds('.film-caption');
            return {fills:art.width===innerWidth && art.height===innerHeight && art.top===0,
              fits:title.top>=bounds('.mast').bottom-1 && title.bottom<cue.top && cue.bottom<=bounds('.transport').top+1};
          });
          assert.deepEqual(geometry,{fills:true,fits:true},width+' × '+height);
        }
        if(route==='/' || route==='/paper/'){
          const paired=await page.locator('.ledger').evaluate(ledger=>{
            const [test,dev]=[...ledger.children].map(node=>node.getBoundingClientRect());
            return Math.abs(test.top-dev.top)<1 && test.left<dev.left;
          });
          assert.ok(paired,'Frozen test and development figures must stay together at '+width);
        }
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),route+' overflows at '+width);
      }
      if(parts.includes('scripts')){
        await page.locator('#theme-toggle').click();
        assert.ok(await page.locator('html').getAttribute('data-theme'));
        if(route==='/'){
          const on = 'Page motion: on. Pause page motion and film';
          const paused = 'Page motion: paused. Resume page motion and film';
          const reduced = 'Page motion: reduced. Turn page motion on';
          const motion = page.locator('#still-toggle');
          for (const reducedMotion of ['no-preference', 'reduce']) {
            await page.emulateMedia({ reducedMotion });
            await page.goto(origin+'/?film=stills');
            const systemReduces = reducedMotion === 'reduce';
            await assertMotion(page, systemReduces ? reduced : on, systemReduces, true);
            if (systemReduces) {
              await motion.click();
              await assertMotion(page, on, false, true);
            }
            await motion.click();
            await assertMotion(page, paused, true, false);
            await page.reload();
            await assertMotion(page, paused, true, false);
            await motion.click();
            await assertMotion(page, on, false, true);
          }
          await page.evaluate(key => localStorage.removeItem(key), config.slug + '-still');
          await page.reload();
          await assertMotion(page, reduced, true, true);
          await page.getByRole('button', { name: 'Pause film' }).click();
          await assertMotion(page, reduced, true, false);
          await page.reload();
          await assertMotion(page, reduced, true, false);
          await motion.click();
          await assertMotion(page, on, false, false);
          await motion.click();
          await assertMotion(page, 'Page motion: paused. Turn page motion on', true, false);
          await motion.click();
          const input = page.locator('#film-time');
          const start = await input.inputValue();
          await page.locator('#film').focus();await page.keyboard.press('k');
          await page.waitForFunction(value => document.querySelector('#film-time').value !== value, start);
          await page.keyboard.press('Space');
          await page.waitForFunction(()=>window.__film);
          const chapter=config.film.chapters.at(-1);
          await page.evaluate(t=>window.__film.seek(t),chapter.start);
          assert.match(await input.getAttribute('aria-valuetext'),new RegExp(chapter.label.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')));
          const img=page.locator('.film-stills img[src="/film/'+chapter.id+'.webp"]');
          assert.ok(await img.evaluate(async image => {
            const source = image.currentSrc || image.getAttribute('src');
            try {
              await image.decode();
            } catch {
              throw Error('Could not decode film still: ' + source);
            }
            return image.naturalWidth > 0;
          }));
          await page.goto(origin+'/?film=1');await page.waitForFunction(()=>window.__film);
          assert.equal(await page.locator('#film').getAttribute('data-tier'),'scene');
          await page.evaluate(()=>document.querySelector('.film-art canvas').getContext('webgl2').getExtension('WEBGL_lose_context').loseContext());
          await page.waitForFunction(()=>document.querySelector('#film').dataset.tier==='stills');
          await page.evaluate(()=>window.__film.seek(0));
        }
        if(route==='/lab/'){
          const sample=page.getByLabel('Invented VIN',{exact:true});
          await page.getByRole('button',{name:'Change one character'}).click();
          assert.match(await page.locator('#verdict').innerText(),/Mismatch/);
          await sample.fill('Q');
          assert.equal(await sample.getAttribute('aria-invalid'),'true');
          await page.getByRole('button',{name:'Restore invented VIN'}).click();
          assert.match(await page.locator('#verdict').innerText(),/Match.*256/);
        }
        if(route==='/' && theme==='light'){
          const gpuFree=await browser.newContext({reducedMotion:'reduce'});
          try{
            await gpuFree.addInitScript(()=>{
              const original=HTMLCanvasElement.prototype.getContext;
              HTMLCanvasElement.prototype.getContext=function(type,...args){
                return type.startsWith('webgl')?null:original.call(this,type,...args);
              };
            });
            const p=await gpuFree.newPage();
            await p.goto(origin+'/?film=6');
            await p.waitForFunction(()=>document.querySelector('#film').dataset.tier==='stills');
            await p.evaluate(()=>window.__film.seek(6));
            const previous=p.locator('.film-stills img[src="/film/finding.webp"]');
            assert.equal(await previous.evaluate(img=>img.style.opacity),'1');
            let release, requested;
            const gate=new Promise(resolve=>{release=resolve});
            const waiting=new Promise(resolve=>{requested=resolve});
            await p.route('**/film/proof*.webp',async route=>{
              requested();await gate;await route.continue();
            });
            const seek=p.evaluate(()=>window.__film.seek(20));
            try {
              await waiting;
              assert.equal(await previous.evaluate(img=>img.style.opacity),'1');
            } finally { release() }
            await seek;
            const visible=p.locator('.film-stills img[src="/film/proof.webp"]');
            assert.equal(await visible.evaluate(img=>img.style.opacity),'1');
            assert.match(await p.locator('#film-time').getAttribute('aria-valuetext'),/Proof/);
          }finally{await gpuFree.close()}
        }
        const plain=await browser.newContext({javaScriptEnabled:false});
        try{
          const p=await plain.newPage();await p.goto(origin+route);
          assert.ok(await p.locator('main h1').textContent());
          if(route==='/')assert.equal(await p.locator('.transcript section').count(),config.film.chapters.length);
        }finally{await plain.close()}
      }
      assert.deepEqual(errors,[],name+' '+theme);
    }finally{await ctx.close()}
  }
  console.log('Passed',name,parts.join(', '),'in both themes');
},['--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']);
