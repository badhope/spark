function normalizeBaseUrl(raw) {
  const text = String(raw || '').trim().replace(/\/+$/, '');
  const url = new URL(text);
  const local = ['127.0.0.1', 'localhost', '::1', '[::1]'].includes(url.hostname);
  if (url.protocol !== 'https:' && !(url.protocol === 'http:' && local)) {
    throw new Error('Spark 地址只允许 https，或本机 http://127.0.0.1');
  }
  return url;
}
module.exports = { normalizeBaseUrl };
