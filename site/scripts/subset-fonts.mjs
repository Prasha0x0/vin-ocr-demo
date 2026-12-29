import { mkdir, readFile, readdir, writeFile, copyFile } from 'node:fs/promises';
import { join } from 'node:path';
import {parse} from 'parse5';
import subsetFont from 'subset-font';
function words(node){
  if(['style','script'].includes(node.tagName))return '';
  return (node.value??'')+(node.attrs??[]).filter(a=>['alt','aria-label','title'].includes(a.name)).map(a=>a.value).join(' ')+(node.childNodes??[]).map(words).join(' ');
}
async function text(dir){
  let all='';
  for(const e of await readdir(dir,{withFileTypes:true})){
    const path=join(dir,e.name);
    if(e.isDirectory())all+=await text(path);
    else if(e.name.endsWith('.html'))all+=words(parse(await readFile(path,'utf8')));
  }
  return all;
}
const used=[...new Set(await text('dist')+'0123456789 Play Pause seconds,')].join('');
const jobs=[
 ['Newsreader','newsreader','@fontsource-variable/newsreader/files/newsreader-latin-opsz-normal.woff2'],
 ['Manrope','manrope','@fontsource-variable/manrope/files/manrope-latin-wght-normal.woff2'],
];
if(/[\u0900-\u097f]/.test(used))jobs.push(['Tiro','devanagari','@fontsource/tiro-devanagari-hindi/files/tiro-devanagari-hindi-devanagari-400-normal.woff2']);
let css='';
for(const dir of ['public/fonts','dist/fonts'])await mkdir(dir,{recursive:true});
for(const [family,name,from] of jobs){
  // The display face uses one weight throughout the workshop. Keep its optical
  // sizes so the small captions and large titles retain their intended shapes.
  const options = name==='newsreader' ? {targetFormat:'woff2',variationAxes:{wght:450}} : {targetFormat:'woff2'};
  const bytes=await subsetFont(await readFile(join('node_modules',from)),used,options);
  await writeFile('public/fonts/'+name+'.woff2',bytes);
  await copyFile('public/fonts/'+name+'.woff2','dist/fonts/'+name+'.woff2');
  for(const alias of name==='devanagari'?['Newsreader','Manrope']:[family])css+='@font-face{font-family:'+alias+';font-style:normal;font-weight:'+(name==='newsreader'?'450':'100 900')+';font-display:swap;src:url(/fonts/'+name+'.woff2) format("woff2");'+(name==='devanagari'?'unicode-range:U+0900-097F;':'')+'}\n';
}
for(const dir of ['public/fonts','dist/fonts'])await writeFile(join(dir,'fonts.css'),css);
console.log(jobs.length+' subsets from '+[...used].length+' characters');
