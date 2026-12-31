// Run with node --test test_export_set.js. Only the event bindings need a DOM.
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {runInNewContext} = require('node:vm');

const script = readFileSync(join(__dirname, 'export_set.js'), 'utf8');
const plan = runInNewContext(script + '\nplanRollFrames', {
  document: {querySelectorAll: () => []},
  $: () => ({addEventListener() {}})
}, {filename:'export_set.js'});

function job(frame, {border = '35mm', labels = true, checked = true, done = false, assignedFrame} = {}) {
  return {
    settings:{film_border:border, border_labels:labels, frame_number:frame},
    check:{checked}, done, assignedFrame
  };
}

test('only selected marked photos advance the roll in export order', () => {
  const jobs = [job(8), job(18, {border:'off'}), job(8, {border:'120', labels:false}),
                job(31, {checked:false}), job(42, {border:'120'}), job(8)];
  const original = structuredClone(jobs);
  assert.deepEqual(Array.from(plan(jobs, true, 8)), [8, null, null, null, 9, 10]);
  assert.deepEqual(jobs, original);
  jobs[3].check.checked = true;
  assert.deepEqual(Array.from(plan(jobs, true, 8)), [8, null, null, 9, 10, 11]);
});

test('manual mode restores each photo’s own number, including duplicates', () => {
  const jobs = [job(6), job(6, {border:'120'}), job(21), job(1, {labels:false})];
  assert.deepEqual(Array.from(plan(jobs, true, 35)), [35, 36, 37, null]);
  assert.deepEqual(Array.from(plan(jobs, false, 35)), [6, 6, 21, null]);
});

test('long sets wrap from 99 to 1 and never use zero', () => {
  const jobs = Array.from({length:103}, () => job(1));
  const frames = Array.from(plan(jobs, true, 98));
  assert.deepEqual(frames.slice(0, 4), [98, 99, 1, 2]);
  assert.deepEqual(frames.slice(99), [98, 99, 1, 2]);
});

test('a retry keeps its place between saved frames when a set resumes', () => {
  const saved = n => job(1, {checked:false, done:true, assignedFrame:n});
  const retry = job(1, {border:'120', assignedFrame:99});
  const jobs = [saved(98), retry, saved(1), job(1)];
  assert.deepEqual(Array.from(plan(jobs, true, 98)), [98, 99, 1, 2]);
});

test('newly selected jobs cannot take a pending retry’s frame', () => {
  const jobs = [job(7), job(7, {checked:false, assignedFrame:7}), job(7)];
  assert.deepEqual(Array.from(plan(jobs, true, 7)), [8, null, 9]);
  jobs[1].check.checked = true;
  assert.deepEqual(Array.from(plan(jobs, true, 7)), [8, 7, 9]);
});
