import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {calculate,invented} from '../src/data/specimen.ts';
test('49 CFR 565.15(c)',()=>{
  const rule = readFileSync(new URL('../../extract/vin/REQUIREMENTS.md',import.meta.url),'utf8');
  const sample = rule.match(/sample VIN `([^`]+)`/)[1];
  assert.equal(calculate(sample.replace('?','4')).digit,'4');
});
test('invented specimen and case folding',()=>{
  const result = calculate(invented.toLowerCase());
  assert.equal(result.sum,256);
  assert.equal(result.remainder,3);
  assert.equal(result.matches,true);
  assert.equal(calculate(invented.slice(0,-1)+'5').matches,false);
});
test('remainder ten uses X',()=>{
  const vin=invented.slice(0,8)+'X'+invented.slice(9,-1)+'5';
  // Changing the last digit from seven to five subtracts four.
  assert.equal(calculate(vin).digit,'X');
});
test('length and excluded letters',()=>{
  for(const bad of [invented.slice(1),invented+'7','ß'+invented.slice(2),...['I','O','Q'].map(c=>c+invented.slice(1))]) assert.equal(calculate(bad),null);
});

test('paste trims only the outside of a VIN',()=>{
  assert.deepEqual(calculate(' '+invented+'  '),calculate(invented));
  assert.equal(calculate(invented.slice(0,3)+' '+invented.slice(3)),null);
});
