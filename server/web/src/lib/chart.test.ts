import test from 'node:test';
import assert from 'node:assert/strict';
import { limitFits, limitLevel } from './chart.ts';

test('limitLevel gives the level at 75 and 90 percent used', () => {
  assert.deepEqual(limitLevel(26, 100), { used: 74, level: 'normal' });
  assert.deepEqual(limitLevel(25, 100), { used: 75, level: 'warning' });
  assert.equal(limitLevel(10, 100).level, 'danger');
  assert.equal(limitLevel(0, 100).level, 'danger');
});

test('limitLevel clamps used to 0..100 and a limit of 0 is fully used', () => {
  assert.equal(limitLevel(120, 100).used, 0);
  assert.equal(limitLevel(5, 0).used, 100);
});

test('limitFits allows a limit up to twice the highest bar', () => {
  assert.equal(limitFits(100, 52), true);
  assert.equal(limitFits(100, 49), false);
  assert.equal(limitFits(100, 0), false);
});
