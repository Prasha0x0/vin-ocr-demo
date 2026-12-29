import test from 'node:test';
import assert from 'node:assert/strict';
import {moment,duration} from '../src/scene/timeline.ts';
test('every stamp returns flush and repeats the opening light',()=>{
  for(let i=0;i<17;i++) assert.deepEqual(moment(duration,i),moment(0,i));
});
test('detections precede extraction, grouping and the stop',()=>{
  assert.equal(moment(6).boxes,1);
  assert.equal(moment(6).lift,0);
  assert.equal(moment(12,16).lift,1);
  assert.equal(moment(15).groups,1);
  assert.equal(moment(20).lock,1);
  assert.equal(moment(25.9,16).lift,0);
});
