import { execFileSync } from 'node:child_process';
import { readFile, writeFile } from 'node:fs/promises';
import config from '../site.config.mjs';
let commit = process.env.BUILD_COMMIT;
if (!commit) {
  try {
    commit = execFileSync('git', ['rev-parse', 'HEAD'], {
      cwd: new URL('../', import.meta.url),
      stdio: ['ignore', 'pipe', 'ignore'],
      encoding: 'utf8',
    }).trim();
  } catch {}
}
if (!commit)
  commit = (await readFile(new URL('../source-revision', import.meta.url), 'utf8')).trim();
if (!/^[0-9a-f]{40}(?:[0-9a-f]{24})?$/.test(commit))
  throw Error('Set BUILD_COMMIT to the full source commit for an archive build');
await writeFile('dist/build.json', JSON.stringify({ commit, domain: config.domain }) + '\n');
