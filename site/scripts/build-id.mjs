import {execFileSync} from 'node:child_process';
import {readFile,writeFile} from 'node:fs/promises';
import config from '../site.config.mjs';
const archived=(await readFile(new URL('../source-revision',import.meta.url),'utf8')).trim();
const commit=process.env.BUILD_COMMIT || (/^[0-9a-f]{40,64}$/.test(archived)
  ? archived : execFileSync('git',['rev-parse','HEAD'],{encoding:'utf8'}).trim());
if(!/^[0-9a-f]{40}(?:[0-9a-f]{24})?$/.test(commit))throw Error('Set BUILD_COMMIT to the full source commit for an archive build');
await writeFile('dist/build.json',JSON.stringify({commit,domain:config.domain})+'\n');
