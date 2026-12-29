import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {readFile,stat} from 'node:fs/promises';
import {join} from 'node:path';
import {parseArgs} from 'node:util';
import {setTimeout as delay} from 'node:timers/promises';
import config,{routes} from '../site.config.mjs';

const origin='https://'+config.domain;
async function identity(dir){
  const id=JSON.parse(await readFile(join(dir,'build.json'),'utf8'));
  assert.equal(id.domain,config.domain,'Build domain differs');
  assert.match(id.commit,/^[a-f0-9]{40}(?:[a-f0-9]{24})?$/);
  return id;
}
function inspect(html,route){
  const title=html.match(/<title>([^<]+)<\/title>/i)?.[1];
  const escaped=config.name.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
  assert.ok(title && (title===escaped || title.endsWith(' | '+escaped)),route+' title');
  const canonical=html.match(/<link\b(?=[^>]*\brel="canonical")(?=[^>]*\bhref="([^"]+)")[^>]*>/gi)??[];
  assert.equal(canonical.length,1,route+' canonical count');
  assert.equal(canonical[0].match(/\bhref="([^"]+)"/)[1],origin+route,route+' canonical');
}
export async function checkDist(dir='dist'){
  const id=await identity(dir);
  for(const route of routes)inspect(await readFile(join(dir,route,'index.html'),'utf8'),route);
  assert.match(await readFile(join(dir,'404.html'),'utf8'),/<title>[^<]*[\s\S]*noindex/);
  assert.match(await readFile(join(dir,'_headers'),'utf8'),/Content-Security-Policy:.*script-src 'self'/);
  const og=await readFile(join(dir,'og.png'));
  assert.ok(og.subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10])) && og.readUInt32BE(16)===1200 && og.readUInt32BE(20)===630,'Open Graph image');
  const sitemap=await readFile(join(dir,'sitemap.xml'),'utf8');
  assert.deepEqual([...sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)].map(m=>m[1]).sort(),routes.map(r=>origin+r).sort());
  if(config.pages.paper)assert.ok((await stat(join(dir,'paper',config.slug+'.pdf'))).size>0);
  return id;
}
export async function checkLive(base,id,signal){
  const get=path=>fetch(base+path,{signal,redirect:'manual',cache:'no-store',headers:{Accept:'text/html,application/json'}});
  for(const route of routes){
    const res=await get(route);assert.equal(res.status,200,route);
    const csp=res.headers.get('content-security-policy')??'';
    assert.match(csp,/(?:^|;\s*)script-src 'self'(?:;|$)/);
    assert.match(csp,/(?:^|;\s*)default-src 'none'(?:;|$)/);
    inspect(await res.text(),route);
  }
  const absent=await get('/missing-'+id.commit+'/');
  assert.equal(absent.status,404,'Unknown page');
  await absent.body?.cancel();
  const live=await get('/build.json');assert.equal(live.status,200);
  assert.deepEqual(await live.json(),id,'Live build differs');
}
async function waitForLive(id){
  const deadline=Date.now()+900000;
  let last;
  while(Date.now()<deadline){
    try{await checkLive(origin,id,AbortSignal.timeout(Math.min(15000,deadline-Date.now())));console.log('Verified',origin,id.commit);return}
    catch(error){last=error}
    await delay(Math.max(0,Math.min(5000,deadline-Date.now())));
  }
  throw Error('Live verification timed out',{cause:last});
}
function wrangler(args){
  const result=spawnSync('wrangler',args,{encoding:'utf8',stdio:['ignore','pipe','pipe'],env:{...process.env,CI:'1',WRANGLER_SEND_METRICS:'false'}});
  if(result.error)throw result.error;
  return result;
}
export function previous(first,run=wrangler){
  const result=run(['deployments','list','--name',config.worker,'--json']);
  if(result.status!==0){
    if(/\bcode:\s*(?:10007|10090)\b/i.test(result.stderr+' '+result.stdout)){console.log('No previous Worker');return}
    throw Error('Worker lookup failed. Existence is unknown.');
  }
  const list=JSON.parse(result.stdout);
  assert.ok(Array.isArray(list),'Unexpected deployment list');
  if(first)throw Error('Worker already exists');
  const current=list.sort((a,b)=>Date.parse(b.created_on)-Date.parse(a.created_on))[0];
  if(!current?.versions?.length)throw Error('Cannot identify current version');
  for(const v of current.versions)console.log('Current version',v.version_id,v.percentage+'%');
}
if(import.meta.main){
  const {values}=parseArgs({options:{first:{type:'boolean'},'dry-run':{type:'boolean'},check:{type:'boolean'}}});
  if(values.check){
    if(values.first||values['dry-run'])throw Error('--check must be used alone');
    await waitForLive(await identity('dist'));
  }else{
    const id=await checkDist();
    const toml=await readFile('wrangler.toml','utf8');
    // Accept only the setup-generated static asset target and approved keys.
    const target=toml.trim().split(/\r?\n/).map(l=>l.trim()).filter(Boolean);
    assert.deepEqual(target,[`name = "${config.worker}"`,target[1],'workers_dev = false','preview_urls = false',`routes = [{ pattern = "${config.domain}", custom_domain = true }]`,'[assets]','directory = "./dist"','not_found_handling = "404-page"','html_handling = "auto-trailing-slash"']);
    assert.match(target[1],/^compatibility_date = "\d{4}-\d{2}-\d{2}"$/);
    assert.equal(config.worker,config.domain.replaceAll('.','-'));
    previous(values.first);
    const result=wrangler(['deploy','--config','wrangler.toml',...(values['dry-run']?['--dry-run']:[])]);
    if(result.status!==0)throw Error('Wrangler deployment command failed');
    if(!values['dry-run'])await waitForLive(id);
  }
}
