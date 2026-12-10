function chooseAuth({ token, cookie, csrf }) {
  if (token) return { 'X-Spark-Token': token };
  if (cookie) return { Cookie: cookie, 'X-Spark-CSRF': csrf || '' };
  return null;
}
module.exports = { chooseAuth };
