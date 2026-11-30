import {test} from 'node:test';
import assert from 'node:assert/strict';
import {reviewFeedback} from './src/stagingReview.ts';

const review = {branch:'master', merge_source_branch:'testing', status:'ready', stale:false, remaining:0, can_approve:false};

test('a validated master proposal explains the required root handoff', () => {
  const feedback = reviewFeedback(review);
  assert.match(feedback.title, /Validation passed.*awaiting root approval/);
  assert.match(feedback.detail, /merge has not happened yet/);
  assert.match(feedback.detail, /Share this review link with root/);
  assert.equal(feedback.waiting, true);
  assert.match(reviewFeedback({...review, branch:'alice/results'}).detail, /destination branch owner/);
});

test('authorized approval guidance distinguishes merge and content publication', () => {
  const feedback = reviewFeedback({...review, can_approve:true});
  assert.match(feedback.detail, /enter a commit message/);
  assert.match(feedback.detail, /Approve and merge/);
  assert.equal(feedback.waiting, false);
  assert.match(reviewFeedback({...review, merge_source_branch:'', can_approve:true}).detail, /Approve and commit/);
});

test('stale comparisons and unresolved conflicts never claim readiness', () => {
  const stale = reviewFeedback({...review, stale:true});
  assert.doesNotMatch(stale.title, /Validation passed/);
  assert.match(stale.detail, /validate again/);
  assert.equal(stale.waiting, false);
  assert.match(reviewFeedback({...review, remaining:1}).title, /^1 unresolved conflict$/);
  assert.match(reviewFeedback({...review, remaining:2}).title, /^2 unresolved conflicts$/);
});

test('drafts explain validation and closed or historical views do not prompt publication', () => {
  assert.match(reviewFeedback({...review, status:'draft'}).detail, /Final approval must come from root/);
  assert.match(reviewFeedback({...review, status:'changes_requested', can_approve:true}).detail, /After it passes/);
  for (const status of ['closed', 'published']) assert.equal(reviewFeedback({...review, status}), null);
  assert.equal(reviewFeedback({...review, historical:true}), null);
});
