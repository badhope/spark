const test = require('node:test');
const assert = require('node:assert/strict');
const { normalizeBaseUrl } = require('../lib/url.js');

test('https is accepted', () => {
  assert.equal(normalizeBaseUrl('https://spark.example.com/').href, 'https://spark.example.com/');
});
test('plain http is loopback-only', () => {
  assert.ok(normalizeBaseUrl('http://127.0.0.1:8765'));
  assert.throws(() => normalizeBaseUrl('http://spark.example.com'));
});
test('garbage is rejected', () => {
  assert.throws(() => normalizeBaseUrl('not a url'));
});
