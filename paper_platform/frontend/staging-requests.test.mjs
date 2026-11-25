import {test} from 'node:test';
import assert from 'node:assert/strict';
import {stagingRequest} from './src/stagingRequests.ts';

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
