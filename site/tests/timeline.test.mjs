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
  assert.equal(moment(27.9,16).lift,0);
});

test('the rake travels from left to right as the camera pulls out to the saved boxes',()=>{
  const open=moment(0), middle=moment(2.5), wide=moment(5);
  assert.ok(open.close > middle.close && middle.close > wide.close);
  assert.ok(open.lampTravel < middle.lampTravel && middle.lampTravel < wide.lampTravel);
  assert.equal(wide.close,0);
  assert.deepEqual(moment(duration),open);
});

test('the ninth cell stays seated through five full seconds of the proof chapter',()=>{
  for(let t=18;t<=23;t+=.1) {
    assert.equal(moment(t,8).lock,1);
    assert.equal(moment(t,8).proof,1);
  }
});
