const SUPPORTED = new Set([
  'python', 'typescript', 'javascript', 'typescriptreact', 'javascriptreact',
  'go', 'rust', 'java', 'kotlin', 'c', 'cpp', 'csharp', 'php', 'ruby',
]);

function no(reason) {
  return { ok: false, reason };
}

function unbalanced(text, quote) {
  let count = 0;
  for (let i = 0; i < text.length; i += 1) {
    if (text[i] === '\\') { i += 1; continue; }
    if (text[i] === quote) count += 1;
  }
  return count % 2 === 1;
}

function shouldTrigger({ enabled = true, language, text = '', offset, hasSelection = false, lineText = '' }) {
  if (!enabled) return no('disabled');
  if (hasSelection) return no('selection');
  if (!SUPPORTED.has(String(language || ''))) return no('unsupported-language');
  if (!Number.isInteger(offset) || offset <= 0 || offset > text.length) return no('bad-offset');
  if (!lineText.trim()) return no('blank-line');
  if (/^\s*(\/\/|#|\/\*|\*|--)/.test(lineText)) return no('comment-line');
  if (language === 'python' && (lineText.includes('#') || lineText.includes('"""') || lineText.includes("'''"))) {
    return no('comment-or-docstring');
  }
  if (['typescript', 'javascript', 'typescriptreact', 'javascriptreact', 'go', 'rust', 'java', 'kotlin', 'c', 'cpp', 'csharp'].includes(language)) {
    if (lineText.includes('//') || lineText.includes('/*')) return no('comment-line');
  }
  const lineStart = text.lastIndexOf('\n', Math.max(0, offset - 1)) + 1;
  const before = text.slice(lineStart, offset);
  if (unbalanced(before, "'") || unbalanced(before, '"') || unbalanced(before, '`')) {
    return no('inside-string');
  }
  return { ok: true, reason: 'ok' };
}

module.exports = { shouldTrigger, SUPPORTED };
