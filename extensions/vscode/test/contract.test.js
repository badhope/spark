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

const { chooseAuth } = require('../lib/auth.js');
test('remote token wins over cookie', () => {
  assert.deepEqual(chooseAuth({ token: 't', cookie: 'c', csrf: 'x' }), { 'X-Spark-Token': 't' });
});
test('local cookie carries csrf', () => {
  assert.deepEqual(chooseAuth({ cookie: 'c', csrf: 'x' }), { Cookie: 'c', 'X-Spark-CSRF': 'x' });
});
test('no credentials returns null', () => {
  assert.equal(chooseAuth({}), null);
});
