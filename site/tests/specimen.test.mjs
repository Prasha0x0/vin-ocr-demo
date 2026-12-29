import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {calculate,invented} from '../src/data/specimen.ts';

test('published specimen and raw engine response match the documented read', async () => {
  const base = new URL('../src/data/', import.meta.url);
  const [photo,raw,log] = await Promise.all(['plate.jpg','answer.json','runs.json'].map(name=>readFile(new URL(name,base))));
  const manifest = JSON.parse(log);
  const shown = manifest.runs.find(run=>run.attempt===manifest.shown_attempt);
  assert.ok(shown);
  assert.equal(createHash('sha256').update(photo).digest('hex'),shown.input_sha256);
  assert.equal(createHash('sha256').update(raw).digest('hex'),shown.response_sha256);
  const answer=JSON.parse(raw);
  assert.equal(answer.text,invented);
  assert.equal(calculate(answer.text).matches,answer.checksum_ok);
  assert.deepEqual(answer.items.find(item=>item.text===answer.text).box,answer.box);
});
