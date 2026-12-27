import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { History, Scorer } from '../src/index.js';
import { network, parseTime } from '../src/riwayat.js';

const cases = JSON.parse(readFileSync(new URL('../../spec/cases.json', import.meta.url), 'utf8'));

function check(actual, item) {
  const where = JSON.stringify(item.record);
  assert.deepEqual([actual.score, actual.level], [item.score, item.level], where);
  assert.equal(actual.pValue, item.p_value, where);
  assert.deepEqual(actual.evidence.map((e) => [e.kind, e.text]), item.evidence.map((e) => [e[0], e[2]]), where);
  actual.evidence.forEach((e, i) => assert.ok(Math.abs(e.bits - item.evidence[i][1]) < 1e-8, where));
}

test('waktu dan alamat', () => {
  for (const [value, expected] of cases.times) assert.equal(parseTime(value), expected, value);
  for (const [value, expected] of cases.addresses) assert.equal(network(value), expected, value);
  assert.equal(parseTime(new Date(5000)), 5);
  assert.equal(parseTime(new Date(NaN)), null);
});

test('satu data', () => {
  const scorer = new Scorer();
  for (const item of cases.single) check(scorer.score(item.record), item);
});

test('riwayat yang bertambah', () => {
  const scorer = new Scorer();
  const history = new History();
  for (const item of cases.stream) {
    check(scorer.score(item.record, history), item);
    history.add(item.record);
  }
  assert.equal(history.size, cases.stream.length);
});

test('belajar, kalibrasi, dan model dari Python', () => {
  const { learned, accepted, model, probes } = cases.trained;
  const scorer = new Scorer();
  for (const [record, spam] of learned) scorer.learn(record, spam);
  scorer.calibrate(accepted, accepted);
  const state = JSON.parse(JSON.stringify(scorer));
  assert.deepEqual([state.asli, state.spam], [model.asli, model.spam]);
  const history = new History(accepted);
  for (const item of probes) {
    check(scorer.score(item.record, history), item);
    check(Scorer.fromJSON(model).score(item.record, history), item);
  }
});

test('input panjang tetap cepat', () => {
  const start = performance.now();
  const text = 'a1. @'.repeat(20_000);
  const record = Object.fromEntries(['company', 'nib', 'npwp', 'email', 'phone', 'ip', 'submitted_at'].map((k) => [k, text]));
  new Scorer().score(record, [record]);
  assert.ok(performance.now() - start < 3000);
});
