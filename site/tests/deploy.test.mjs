import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,mkdir,writeFile,rm,readFile} from 'node:fs/promises';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {createServer} from 'node:http';
import config,{routes} from '../site.config.mjs';
import {checkDist,checkLive,previous} from '../scripts/deploy.mjs';
const base='https://'+config.domain;
const id={domain:config.domain,commit:'a'.repeat(40)};
const html=r=>'<title>'+config.name+'</title><link rel="canonical" href="'+base+r+'">';
test('preflight accepts a complete build, rejects wrong domain and missing files',async t=>{
  const dir=await mkdtemp(join(tmpdir(),'release-test-'));
  t.after(()=>rm(dir,{recursive:true,force:true}));
  for(const r of routes){await mkdir(join(dir,r),{recursive:true});await writeFile(join(dir,r,'index.html'),html(r))}
  const files={'404.html':'<title>Missing</title><meta name="robots" content="noindex">','_headers':"Content-Security-Policy: script-src 'self'",'build.json':JSON.stringify(id),'og.png':await readFile('public/og.png'),'sitemap.xml':routes.map(r=>'<loc>'+base+r+'</loc>').join('')};
  if(config.pages.paper)files['paper/'+config.slug+'.pdf']='%PDF';
  for(const [p,v] of Object.entries(files))await writeFile(join(dir,p),v);
  assert.deepEqual(await checkDist(dir),id);
  await writeFile(join(dir,'build.json'),JSON.stringify({...id,domain:'example.invalid'}));
  await assert.rejects(checkDist(dir),/domain/);
  await writeFile(join(dir,'build.json'),JSON.stringify(id));await rm(join(dir,'_headers'));await assert.rejects(checkDist(dir),/ENOENT/);
});
test('live checks status, CSP, title, canonical, missing route and build identity',async t=>{
  let fault='';
  const server=createServer((req,res)=>{
    const r=req.url;
    if(r==='/build.json')return res.end(JSON.stringify(fault==='id'?{...id,commit:'b'.repeat(40)}:id));
    if(!routes.includes(r)){res.statusCode=fault==='404'?200:404;return res.end()}
    if(fault!=='csp')res.setHeader('Content-Security-Policy',"default-src 'none'; script-src 'self';");
    res.statusCode=fault==='status'?500:200;
    res.end(fault==='title'?html(r).replace('<title>','<title>other '):html(fault==='canonical'?'/other/':r));
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  t.after(()=>{server.closeAllConnections();server.close()});
  const check=()=>checkLive('http://127.0.0.1:'+server.address().port,id,AbortSignal.timeout(2000));
  await check();
  for(fault of ['status','csp','title','canonical','404','id'])await assert.rejects(check());
});
test('first deploy fails closed on unknown errors and existing Workers',()=>{
  assert.throws(()=>previous(true,()=>({status:1,stderr:'network unavailable'})),/unknown/);
  assert.throws(()=>previous(true,()=>({status:0,stdout:'[]'})),/exists/);
  previous(true,()=>({status:1,stderr:'[code: 10090]'}));
});
