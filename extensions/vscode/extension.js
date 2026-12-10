// Spark inline edit for VS Code.
// No build step: plain CommonJS, built-in http/https only.
const http = require('http');
const https = require('https');
const vscode = require('vscode');
const { normalizeBaseUrl } = require('./lib/url');
const { chooseAuth } = require('./lib/auth');

const SECRET_COOKIE = 'spark.authCookie';
const SECRET_CSRF = 'spark.csrf';
const SECRET_TOKEN = 'spark.remoteToken';

function requestRaw(baseUrl, path, body, headers) {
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
    req.on('error', reject);
    req.write(payload);
    req.end();
  });
}

async function requestJson(baseUrl, path, body, headers) {
  const res = await requestRaw(baseUrl, path, body, headers);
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
  context.subscriptions.push(
    vscode.commands.registerCommand('spark.login', () => login(context)),
    vscode.commands.registerCommand('spark.pair', () => pair(context)),
    vscode.commands.registerCommand('spark.token', () => pasteToken(context)),
    vscode.commands.registerCommand('spark.configure', () => configure(context)),
    vscode.commands.registerCommand('spark.editSelection', () => editSelection(context)),
    vscode.commands.registerCommand('spark.nextEdit', () => nextEdit(context)),
  );
}

function deactivate() {}

module.exports = { activate, deactivate, buildEditRequest };
