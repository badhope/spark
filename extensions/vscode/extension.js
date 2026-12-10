// Spark inline edit for VS Code.
// No build step: plain CommonJS, built-in http/https only.
const http = require('http');
const https = require('https');
const vscode = require('vscode');
const { normalizeBaseUrl } = require('./lib/url');
const { chooseAuth } = require('./lib/auth');
const { shouldTrigger } = require('./lib/nes');

const SECRET_COOKIE = 'spark.authCookie';
const SECRET_CSRF = 'spark.csrf';
const SECRET_TOKEN = 'spark.remoteToken';
const STATS_KEY = 'spark.nesStats';
const WARMUP_KEY = 'spark.warmupAt';
let nesDecoration = null;
let nesPending = null;
let nesTimer = null;
let nesEditor = null;
let nesPosition = null;
let nesText = '';

function requestRaw(baseUrl, path, body, headers, signal) {
  return new Promise((resolve, reject) => {
    const url = new URL(path, baseUrl);
    const payload = Buffer.from(JSON.stringify(body || {}));
    const lib = url.protocol === 'https:' ? https : http;
    const req = lib.request(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Content-Length': payload.length,
        ...headers,
      },
      timeout: 120000,
    }, (res) => {
      const chunks = [];
      res.on('data', (chunk) => chunks.push(chunk));
      res.on('end', () => {
        const text = Buffer.concat(chunks).toString('utf8');
        let parsed = {};
        try { parsed = text ? JSON.parse(text) : {}; } catch { parsed = { error: text.slice(0, 300) }; }
        resolve({ status: res.statusCode, body: parsed, headers: res.headers });
      });
    });
    req.on('timeout', () => req.destroy(new Error('请求超时（120s）')));
    if (signal) {
      if (signal.aborted) { req.destroy(new Error('aborted')); }
      else signal.addEventListener('abort', () => req.destroy(new Error('aborted')), { once: true });
    }
    req.on('error', reject);
    req.write(payload);
    req.end();
  });
}

async function requestJson(baseUrl, path, body, headers, signal) {
  const res = await requestRaw(baseUrl, path, body, headers, signal);
  if (res.status >= 200 && res.status < 300) return res.body;
  throw Object.assign(new Error(res.body.error || `HTTP ${res.status}`), { status: res.status, payload: res.body });
}

async function authHeaders(context) {
  const auth = chooseAuth({
    token: await context.secrets.get(SECRET_TOKEN) || '',
    cookie: await context.secrets.get(SECRET_COOKIE) || vscode.workspace.getConfiguration('spark').get('authCookie') || '',
    csrf: await context.secrets.get(SECRET_CSRF) || vscode.workspace.getConfiguration('spark').get('csrf') || '',
  });
  if (!auth) throw new Error('还没连接 Spark；先运行 “Spark: 用配对码登录”，或 “Spark: 粘贴远程 Token”。');
  return auth;
}

async function pair(context) {
  const cfg = vscode.workspace.getConfiguration('spark');
  const baseUrlText = await vscode.window.showInputBox({ prompt: 'Spark 地址', value: cfg.get('baseUrl'), ignoreFocusOut: true });
  if (!baseUrlText) return;
  let baseUrl;
  try { baseUrl = normalizeBaseUrl(baseUrlText); } catch (error) { vscode.window.showErrorMessage(error.message); return; }
  const code = await vscode.window.showInputBox({ prompt: '本机生成的 6 位配对码', ignoreFocusOut: true, validateInput: (v) => /^\d{6}$/.test(v) ? '' : '请输入 6 位数字' });
  if (!code) return;
  try {
    const res = await requestRaw(baseUrl, '/api/pair/claim', { code, name: 'VS Code' }, {});
    if (res.status !== 200 || !res.body.token) throw new Error(res.body.error || `HTTP ${res.status}`);
    await cfg.update('baseUrl', baseUrl.toString().replace(/\/$/, ''), vscode.ConfigurationTarget.Global);
    await context.secrets.store(SECRET_TOKEN, String(res.body.token));
    await context.secrets.delete(SECRET_COOKIE);
    await context.secrets.delete(SECRET_CSRF);
    const until = res.body.expires_at ? new Date(res.body.expires_at * 1000).toLocaleString() : '未知';
    vscode.window.showInformationMessage(`Spark 已配对，Token 有效期至 ${until}。`);
    prewarm(context);
  } catch (error) {
    vscode.window.showErrorMessage(`Spark 配对失败：${error.message}`);
  }
}

async function pasteToken(context) {
  const cfg = vscode.workspace.getConfiguration('spark');
  const baseUrlText = await vscode.window.showInputBox({ prompt: 'Spark 地址', value: cfg.get('baseUrl'), ignoreFocusOut: true });
  if (!baseUrlText) return;
  let baseUrl;
  try { baseUrl = normalizeBaseUrl(baseUrlText); } catch (error) { vscode.window.showErrorMessage(error.message); return; }
  const token = await vscode.window.showInputBox({ prompt: '粘贴 X-Spark-Token（配对时只显示一次）', password: true, ignoreFocusOut: true });
  if (!token) return;
  await cfg.update('baseUrl', baseUrl.toString().replace(/\/$/, ''), vscode.ConfigurationTarget.Global);
  await context.secrets.store(SECRET_TOKEN, token.trim());
  await context.secrets.delete(SECRET_COOKIE);
  await context.secrets.delete(SECRET_CSRF);
  vscode.window.showInformationMessage('Spark Token 已保存到 SecretStorage。');
  prewarm(context);
}

function buildEditRequest(document, selection, instruction, mode) {
  const body = {
    mode,
    path: vscode.workspace.asRelativePath(document.uri, false),
    language: document.languageId,
    instruction,
    selected: mode === 'edit' ? document.getText(selection) : '',
  };
  if (mode === 'nes') {
    const text = document.getText();
    const offset = document.offsetAt(selection.active);
    body.prefix = text.slice(Math.max(0, offset - 3000), offset);
    body.suffix = text.slice(offset, Math.min(text.length, offset + 1500));
  }
  return body;
}

async function login(context) {
  const cfg = vscode.workspace.getConfiguration('spark');
  const baseUrlText = await vscode.window.showInputBox({ prompt: 'Spark 地址', value: cfg.get('baseUrl'), ignoreFocusOut: true });
  if (!baseUrlText) return;
  let baseUrl;
  try { baseUrl = normalizeBaseUrl(baseUrlText); } catch (error) { vscode.window.showErrorMessage(error.message); return; }
  const username = await vscode.window.showInputBox({ prompt: '用户名', ignoreFocusOut: true });
  if (!username) return;
  const password = await vscode.window.showInputBox({ prompt: '密码（只用于本次登录，不保存）', password: true, ignoreFocusOut: true });
  if (!password) return;
  try {
    const res = await requestRaw(baseUrl, '/api/auth/login', { username, password }, {});
    if (res.status !== 200) throw new Error(res.body.error || `HTTP ${res.status}`);
    const cookies = res.headers['set-cookie'] || [];
    const cookie = String(cookies[0] || '').split(';')[0];
    if (!cookie) throw new Error('登录成功但没有拿到 Cookie');
    await cfg.update('baseUrl', baseUrl.toString().replace(/\/$/, ''), vscode.ConfigurationTarget.Global);
    await context.secrets.store(SECRET_COOKIE, cookie);
    await context.secrets.store(SECRET_CSRF, String(res.body.csrf || ''));
    vscode.window.showInformationMessage('Spark 已登录，凭据保存在 VS Code SecretStorage。');
    prewarm(context);
  } catch (error) {
    vscode.window.showErrorMessage(`Spark 登录失败：${error.message}`);
  }
}

async function previewReplacement(document, selection, result) {
  const original = document.getText(selection);
  const full = document.getText();
  const start = document.offsetAt(selection.start);
  const end = document.offsetAt(selection.end);
  const before = full.slice(0, start);
  const after = full.slice(end);
  const language = document.languageId;
  const left = await vscode.workspace.openTextDocument({ content: before + original + after, language });
  const right = await vscode.workspace.openTextDocument({ content: before + result.text + after, language });
  await vscode.commands.executeCommand('vscode.diff', left.uri, right.uri, `Spark 预览: ${document.fileName.split(/[\\/]/).pop()}`);
  return original;
}

async function applyPreview(context, document, original, result) {
  const choice = await vscode.window.showWarningMessage('应用这次替换？文件会被改写。', { modal: true }, '应用');
  if (choice !== '应用') return false;
  const baseUrl = normalizeBaseUrl(vscode.workspace.getConfiguration('spark').get('baseUrl'));
  await requestJson(baseUrl, '/api/inline_edit/apply', {
    path: vscode.workspace.asRelativePath(document.uri, false),
    selected: original,
    replacement: result.text,
    base_sha256: result.base_sha256 || '',
  }, await authHeaders(context));
  await vscode.commands.executeCommand('workbench.action.files.revert');
  vscode.window.showInformationMessage(`Spark 已应用（${result.model || '模型'}，${Math.round(result.latency_ms || 0)}ms）`);
  return true;
}

async function editSelection(context) {
  const editor = vscode.window.activeTextEditor;
  if (!editor || editor.selection.isEmpty) {
    vscode.window.showWarningMessage('先选中要改的代码。');
    return;
  }
  const instruction = await vscode.window.showInputBox({ prompt: '怎么改？例如：加上空值保护并补测试', ignoreFocusOut: true });
  if (!instruction) return;
  const document = editor.document;
  const selection = editor.selection;
  const baseUrl = normalizeBaseUrl(vscode.workspace.getConfiguration('spark').get('baseUrl'));
  try {
    const headers = await authHeaders(context);
    const result = await vscode.window.withProgress(
      { location: vscode.ProgressLocation.Notification, title: 'Spark 正在生成内联编辑…' },
      () => requestJson(baseUrl, '/api/inline_edit', buildEditRequest(document, selection, instruction, 'edit'), headers),
    );
    if (!result.ok || !String(result.text || '').trim()) {
      vscode.window.showWarningMessage('模型没有给出可应用的替换。');
      return;
    }
    const original = await previewReplacement(document, selection, result);
    await applyPreview(context, document, original, result);
  } catch (error) {
    vscode.window.showErrorMessage(`Spark: ${error.message}`);
  }
}


async function bumpStat(context, field) {
  const stats = context.globalState.get(STATS_KEY) || { shown: 0, accepted: 0, dismissed: 0 };
  stats[field] = Number(stats[field] || 0) + 1;
  await context.globalState.update(STATS_KEY, stats);
}

async function prewarm(context) {
  const cfg = vscode.workspace.getConfiguration('spark');
  if (!cfg.get('warmup')) return;
  const last = Number(context.globalState.get(WARMUP_KEY) || 0);
  if (Date.now() - last < 10 * 60 * 1000) return;
  await context.globalState.update(WARMUP_KEY, Date.now());
  try {
    const baseUrl = normalizeBaseUrl(cfg.get('baseUrl'));
    await requestJson(baseUrl, '/api/inline_edit/warmup', {}, await authHeaders(context));
  } catch (_) {
    // Warmup is best-effort; the first real edit still works if it fails.
  }
}

async function dismissNes(context) {
  const stats = context.globalState.get(STATS_KEY) || {};
  if (nesText) await bumpStat(context, 'dismissed');
  clearNes();
}

async function showNesStats(context) {
  const stats = context.globalState.get(STATS_KEY) || { shown: 0, accepted: 0, dismissed: 0 };
  const rate = stats.shown ? Math.round((stats.accepted / stats.shown) * 1000) / 10 : 0;
  vscode.window.showInformationMessage(`Spark NES：展示 ${stats.shown}，接受 ${stats.accepted}，忽略 ${stats.dismissed}，接受率 ${rate}%。`);
}

function clearNes() {
  if (nesTimer) { clearTimeout(nesTimer); nesTimer = null; }
  if (nesPending) { nesPending.abort(); nesPending = null; }
  if (nesDecoration) { nesDecoration.dispose(); nesDecoration = null; }
  nesEditor = null;
  nesPosition = null;
  nesText = '';
  vscode.commands.executeCommand('setContext', 'spark.nesVisible', false);
}

function scheduleNes(context, editor) {
  const cfg = vscode.workspace.getConfiguration('spark');
  if (!cfg.get('nes.enabled')) { clearNes(); return; }
  if (!editor || editor !== vscode.window.activeTextEditor) { clearNes(); return; }
  if (!editor.selection.isEmpty) { clearNes(); return; }
  const delay = Math.max(200, Number(cfg.get('nes.debounceMs') || 700));
  if (nesTimer) clearTimeout(nesTimer);
  nesTimer = setTimeout(() => { nesTimer = null; requestNes(context, editor); }, delay);
}

async function requestNes(context, editor) {
  if (!editor || editor !== vscode.window.activeTextEditor || !editor.selection.isEmpty) return;
  const document = editor.document;
  const position = editor.selection.active;
  const text = document.getText();
  const offset = document.offsetAt(position);
  const guard = shouldTrigger({
    enabled: vscode.workspace.getConfiguration('spark').get('nes.enabled'),
    language: document.languageId,
    text,
    offset,
    hasSelection: false,
    lineText: document.lineAt(position.line).text,
  });
  if (!guard.ok) { clearNes(); return; }
  if (nesPending) nesPending.abort();
  const controller = new AbortController();
  nesPending = controller;
  const baseUrl = normalizeBaseUrl(vscode.workspace.getConfiguration('spark').get('baseUrl'));
  try {
    const result = await requestJson(
      baseUrl,
      '/api/inline_edit',
      buildEditRequest(document, new vscode.Selection(position, position), '', 'nes'),
      await authHeaders(context),
      controller.signal,
    );
    if (controller.signal.aborted || !result.text || !result.text.trim()) return;
    if (editor !== vscode.window.activeTextEditor || !editor.selection.isEmpty) return;
    if (document.offsetAt(editor.selection.active) !== offset) return;
    nesDecoration = vscode.window.createTextEditorDecorationType({
      after: {
        contentText: String(result.text).slice(0, 500).replace(/\n/g, ' ⏎ '),
        color: new vscode.ThemeColor('editorGhostText.foreground'),
        fontStyle: 'italic',
      },
    });
    editor.setDecorations(nesDecoration, [{ range: new vscode.Range(position, position) }]);
    nesEditor = editor;
    nesPosition = position;
    nesText = String(result.text);
    vscode.commands.executeCommand('setContext', 'spark.nesVisible', true);
    await bumpStat(context, 'shown');
  } catch (error) {
    if (!controller.signal.aborted) clearNes();
  } finally {
    if (nesPending === controller) nesPending = null;
  }
}

async function acceptNes(context) {
  if (!nesText || !nesEditor || !nesPosition) return;
  const editor = nesEditor;
  const edit = new vscode.WorkspaceEdit();
  edit.insert(editor.document.uri, nesPosition, nesText);
  const applied = await vscode.workspace.applyEdit(edit);
  if (applied) {
    await bumpStat(context, 'accepted');
    vscode.window.showInformationMessage('Spark NES 已插入，Ctrl+Z 可撤销。');
  }
  clearNes();
}

async function toggleNes(context) {
  const cfg = vscode.workspace.getConfiguration('spark');
  const next = !cfg.get('nes.enabled');
  await cfg.update('nes.enabled', next, vscode.ConfigurationTarget.Global);
  clearNes();
  vscode.window.showInformationMessage(next ? 'Spark NES 已开启：停笔 0.7s 后给建议，Tab 接受，Esc 忽略。' : 'Spark NES 已关闭。');
}

async function nextEdit(context) {
  const editor = vscode.window.activeTextEditor;
  if (!editor) return;
  const baseUrl = normalizeBaseUrl(vscode.workspace.getConfiguration('spark').get('baseUrl'));
  try {
    const result = await requestJson(baseUrl, '/api/inline_edit', buildEditRequest(editor.document, editor.selection, '', 'nes'), await authHeaders(context));
    if (!result.ok || !String(result.text || '').trim()) {
      vscode.window.showInformationMessage('Spark：这里没有合适的下一处编辑。');
      return;
    }
    const edit = new vscode.WorkspaceEdit();
    edit.insert(editor.document.uri, editor.selection.active, result.text);
    await vscode.workspace.applyEdit(edit);
    vscode.window.showInformationMessage(`Spark NES（${Math.round(result.latency_ms || 0)}ms，未自动保存）`);
  } catch (error) {
    vscode.window.showErrorMessage(`Spark: ${error.message}`);
  }
}

async function configure(context) {
  const baseUrlText = await vscode.window.showInputBox({ prompt: 'Spark 地址（手动 Cookie 模式）', ignoreFocusOut: true });
  if (!baseUrlText) return;
  try { normalizeBaseUrl(baseUrlText); } catch (error) { vscode.window.showErrorMessage(error.message); return; }
  const cookie = await vscode.window.showInputBox({ prompt: '粘贴 Cookie（spark_auth=...）', password: true, ignoreFocusOut: true });
  const csrf = await vscode.window.showInputBox({ prompt: '粘贴 csrf', password: true, ignoreFocusOut: true });
  await vscode.workspace.getConfiguration('spark').update('baseUrl', baseUrlText, vscode.ConfigurationTarget.Global);
  if (cookie) await context.secrets.store(SECRET_COOKIE, cookie);
  if (csrf) await context.secrets.store(SECRET_CSRF, csrf);
  vscode.window.showInformationMessage('Spark 连接已保存到 SecretStorage。');
}

function activate(context) {
  prewarm(context);
  context.subscriptions.push(
    vscode.commands.registerCommand('spark.login', () => login(context)),
    vscode.commands.registerCommand('spark.pair', () => pair(context)),
    vscode.commands.registerCommand('spark.token', () => pasteToken(context)),
    vscode.commands.registerCommand('spark.configure', () => configure(context)),
    vscode.commands.registerCommand('spark.editSelection', () => editSelection(context)),
    vscode.commands.registerCommand('spark.nextEdit', () => nextEdit(context)),
    vscode.commands.registerCommand('spark.toggleNes', () => toggleNes(context)),
    vscode.commands.registerCommand('spark.acceptNes', () => acceptNes(context)),
    vscode.commands.registerCommand('spark.dismissNes', () => dismissNes(context)),
    vscode.commands.registerCommand('spark.nesStats', () => showNesStats(context)),
    vscode.window.onDidChangeTextEditorSelection((event) => scheduleNes(context, event.textEditor)),
    vscode.workspace.onDidChangeTextDocument((event) => {
      const editor = vscode.window.activeTextEditor;
      if (editor && event.document === editor.document) scheduleNes(context, editor);
    }),
    vscode.window.onDidChangeActiveTextEditor(() => clearNes()),
    vscode.workspace.onDidChangeConfiguration((event) => {
      if (event.affectsConfiguration('spark.nes')) clearNes();
    }),
  );
}

function deactivate() {}

module.exports = { activate, deactivate, buildEditRequest };
