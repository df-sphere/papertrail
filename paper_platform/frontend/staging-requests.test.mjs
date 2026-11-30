import {test} from 'node:test';
import assert from 'node:assert/strict';
import {stagingRead, stagingRequest} from './src/stagingRequests.ts';

test('a stalled staging request rejects and late completion cannot change its outcome', async () => {
  let finish;
  const pending = new Promise(resolve => { finish = resolve; });
  let signal;
  const result = stagingRequest(value => { signal = value; return pending; }, 10);
  await assert.rejects(result, /taking too long/);
  assert.equal(signal.aborted, true);
  finish({id: 'saved-proposal'});
  await assert.rejects(result, /taking too long/);
});

test('success and server errors are retained, including a late network error', async () => {
  const value = {id: 'saved-proposal'};
  assert.equal(await stagingRequest(() => Promise.resolve(value)), value);
  const failure = new Error('Permission denied');
  await assert.rejects(stagingRequest(() => Promise.reject(failure)), error => error === failure);
  let fail;
  const pending = new Promise((_resolve, reject) => { fail = reject; });
  await assert.rejects(stagingRequest(() => pending, 10), /taking too long/);
  fail(new Error('Connection closed after timeout'));
  await new Promise(resolve => setTimeout(resolve, 0));
});

test('a stalled read retries once and ignores the late first response', async () => {
  let calls = 0, retries = 0, finish;
  const signals = [];
  const result = await stagingRead(signal => {
    signals.push(signal);
    return ++calls === 1 ? new Promise(resolve => {finish = resolve;}) : Promise.resolve('current list');
  }, {timeoutMs:10,onRetry:()=>retries++});
  assert.equal(result,'current list');
  assert.equal(calls,2); assert.equal(retries,1);
  assert.equal(signals[0].aborted,true);
  finish('outdated list');
  await new Promise(resolve=>setTimeout(resolve,0));
  assert.equal(result,'current list');
});

test('permanent read failures stop after two attempts with a loading-specific message', async () => {
  const signals=[];
  await assert.rejects(stagingRead(signal=>{signals.push(signal);return new Promise(()=>{});}, {timeoutMs:10}),
    error=>/proposal list could not be loaded after retrying/.test(error.message) && !/creation|duplicate/.test(error.message));
  assert.equal(signals.length,2);
  assert.ok(signals.every(signal=>signal.aborted));
});

test('cancelling a pending read releases it immediately without another attempt', async () => {
  const controller=new AbortController();
  let running, retries=0;
  const pending=stagingRead(signal=>{running=signal;return new Promise(()=>{});},
    {signal:controller.signal,onRetry:()=>retries++});
  await Promise.resolve();
  controller.abort();
  await assert.rejects(pending, error=>error.name==='AbortError');
  assert.equal(running.aborted,true); assert.equal(retries,0);
  let invoked=false;
  await assert.rejects(stagingRead(()=>{invoked=true;return Promise.resolve('stale');}, {signal:controller.signal}),
    error=>error.name==='AbortError');
  assert.equal(invoked,false);
});

test('read retry keeps authorization failures and never retries ordinary writes', async () => {
  let reads=0,writes=0;
  const forbidden=Object.assign(new Error('Permission denied'),{status:403});
  await assert.rejects(stagingRead(()=>{reads++;return Promise.reject(forbidden);}),error=>error===forbidden);
  assert.equal(reads,1);
  await assert.rejects(stagingRequest(()=>{writes++;return new Promise(()=>{});},10),/taking too long/);
  assert.equal(writes,1);
  let attempts=0;
  assert.equal(await stagingRead(()=>++attempts===1 ? Promise.reject(Object.assign(new Error('Unavailable'),{status:503})) : Promise.resolve('recovered')), 'recovered');
  assert.equal(attempts,2);
});
