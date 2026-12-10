const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { shouldTrigger } = require('../lib/nes.js');

const negatives = JSON.parse(fs.readFileSync(path.join(__dirname, '../../../evals/inline/nes-negatives.json'), 'utf8')).cases;

test('all negative NES fixtures are suppressed', () => {
  for (const item of negatives) {
    const got = shouldTrigger(item);
    assert.equal(got.ok, false, `${item.id} should be suppressed, got ${JSON.stringify(got)}`);
  }
});

test('ordinary code line triggers', () => {
  assert.equal(shouldTrigger({ enabled: true, language: 'python', text: 'x = 1', offset: 3, lineText: 'x = 1' }).ok, true);
});
test('cursor inside a string is suppressed', () => {
  assert.equal(shouldTrigger({ enabled: true, language: 'python', text: "s = 'hi'", offset: 6, lineText: "s = 'hi'" }).ok, false);
});
