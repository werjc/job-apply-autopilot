#!/usr/bin/env node
/**
 * Dependency-free Chrome DevTools Protocol CLI for job-application automation.
 * Requires Node.js 22+ (global WebSocket + fetch).
 *
 * Design notes:
 * - Keep CDP bound to loopback. It is a privileged control channel, not a public API.
 * - Coordinates are CSS pixels from the live page. Never cache them across scrolls/viewport changes.
 * - "Trusted" Input.* events can still be dropped when a tab is hidden; interactive commands wake it first.
 * - This CLI never reads cookies, local storage or credential stores. It only executes what you ask.
 */
import fs from 'node:fs';
import path from 'node:path';

let argv = process.argv.slice(2);
const aliases = { tabs: 'list', info: 'version', screenshot: 'shot' };
if (aliases[argv[0]]) argv[0] = aliases[argv[0]];
const command = argv[0];
if (!command || command === '--help' || command === '-h') {
  console.log(`Usage: node scripts/cdp.mjs <command> [options]

Inspect / tabs:
  tabs (or list) [--match TEXT] [--json]              List page targets (alias: list)
  info (or version)                                    Browser version
  new URL                                              Open a new tab
  close TARGET_ID                                      Close a tab
  wake --match TEXT                                    Lifecycle active + focus emulation; report visibility

Read / evaluate:
  eval [--file script.js | --expr JS] --match TEXT [--await] [--wake] [--user-gesture] [--timeout MS]
       A positional file also works: eval scripts/page-probe.js --match HOST
  send --match TEXT --method Domain.method [--params-json '{"k":"v"}'] [--wake]

Interact (CSS pixel coordinates unless selector is used):
  click X Y [--match TEXT] [--button left|right|middle] [--count 1..3] [--modifiers ctrl,shift,alt,meta] [--wait MS]
  type TEXT --match TEXT [--selector CSS] [--clear] [--wait MS]
  key NAME [--match TEXT] [--modifiers ctrl,shift,alt,meta] [--wait MS]
       NAME: Enter, Tab, Escape, Backspace, Delete, Space, ArrowUp/Down/Left/Right, Home, End, PageUp, PageDown, F5, F12, or a single character
  scroll X Y DELTA_Y [--match TEXT] [--delta-x N] [--wait MS]
  upload --match TEXT (--selector CSS --file PATH) OR upload SELECTOR PATH --match TEXT

Evidence (use sparingly; text state is cheaper and less sensitive):
  shot --match TEXT --out PATH [--full] [--wake]        (alias: screenshot)

Common options: --host 127.0.0.1 --port 9222 --timeout 30000
Environment: JOB_CDP_HOST, JOB_CDP_PORT`);
  process.exit(command ? 0 : 2);
}

const opts = { host: process.env.JOB_CDP_HOST || '127.0.0.1', port: Number(process.env.JOB_CDP_PORT || 9222), timeout: 30000 };
const positional = [];
const booleanFlags = new Set(['json', 'await', 'wake', 'user-gesture', 'full', 'clear']);
for (let i = 1; i < argv.length; i++) {
  const a = argv[i];
  if (a.startsWith('--')) {
    const k = a.slice(2);
    if (booleanFlags.has(k)) { opts[k] = true; }
    else {
      if (i + 1 >= argv.length) die(`Missing value for --${k}`);
      const v = argv[++i];
      if (k === 'port' || k === 'timeout' || k === 'wait' || k === 'count' || k === 'delta-x') opts[k] = Number(v);
      else opts[k] = v;
    }
  } else positional.push(a);
}
if (!Number.isFinite(opts.port) || opts.port <= 0) die('Invalid --port');
if (!Number.isFinite(opts.timeout) || opts.timeout <= 0) die('Invalid --timeout');

function die(msg, code = 1) { console.error(String(msg)); process.exit(code); }
function sleep(ms) { return new Promise(r => setTimeout(r, Math.max(0, Number(ms) || 0))); }
function cssStr(s) { return JSON.stringify(String(s)); }

async function httpText(method, urlPath) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), Math.min(opts.timeout, 15000));
  try {
    const res = await fetch(`http://${opts.host}:${opts.port}${urlPath}`, { method, signal: ctrl.signal });
    const text = await res.text();
    if (!res.ok) throw new Error(`HTTP ${res.status}: ${text.slice(0, 300)}`);
    return text;
  } finally { clearTimeout(timer); }
}
async function httpJSON(method, urlPath) {
  const text = await httpText(method, urlPath);
  try { return JSON.parse(text); } catch { throw new Error(`Non-JSON response from CDP: ${text.slice(0, 300)}`); }
}
async function pages(match) {
  const list = await httpJSON('GET', '/json/list');
  let items = list.filter(t => t.type === 'page');
  if (match) {
    const needle = String(match).toLowerCase();
    items = items.filter(t => `${t.url || ''} ${t.title || ''}`.toLowerCase().includes(needle));
  }
  return items;
}

class CDP {
  constructor(wsUrl) {
    this.wsUrl = wsUrl;
    this.id = 0;
    this.pending = new Map();
  }
  async open() {
    if (typeof WebSocket !== 'function') throw new Error('This tool needs Node.js 22+ with global WebSocket.');
    this.ws = new WebSocket(this.wsUrl);
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('Timed out opening CDP WebSocket')), Math.min(opts.timeout, 15000));
      this.ws.addEventListener('open', () => { clearTimeout(timer); resolve(); }, { once: true });
      this.ws.addEventListener('error', () => { clearTimeout(timer); reject(new Error('CDP WebSocket error (is the browser alive?)')); }, { once: true });
    });
    this.ws.addEventListener('message', async (event) => {
      let data = event.data;
      if (typeof data !== 'string') {
        if (data instanceof ArrayBuffer) data = Buffer.from(data).toString('utf8');
        else if (typeof data?.text === 'function') data = await data.text();
        else data = String(data);
      }
      let msg;
      try { msg = JSON.parse(data); } catch { return; }
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject, timer } = this.pending.get(msg.id);
        clearTimeout(timer);
        this.pending.delete(msg.id);
        if (msg.error) reject(new Error(`${msg.error.message} (code ${msg.error.code})`)); else resolve(msg.result);
      }
    });
    this.ws.addEventListener('close', () => {
      for (const { reject, timer } of this.pending.values()) { clearTimeout(timer); reject(new Error('CDP connection closed')); }
      this.pending.clear();
    });
  }
  send(method, params = {}, timeoutMs = opts.timeout) {
    const id = ++this.id;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => { this.pending.delete(id); reject(new Error(`CDP timeout after ${timeoutMs}ms: ${method}`)); }, timeoutMs);
      this.pending.set(id, { resolve, reject, timer });
      try { this.ws.send(JSON.stringify({ id, method, params })); } catch (e) { clearTimeout(timer); this.pending.delete(id); reject(e); }
    });
  }
  close() { try { this.ws.close(); } catch {} }
}

async function pickTarget(match) {
  const list = await pages(match);
  if (!list.length) throw new Error(match ? `No page target matches: ${match}` : 'No page targets. Open a URL with browser_launch.py first.');
  if (!match && list.length > 1) throw new Error(`Found ${list.length} page targets; pass --match with a URL substring or title.`);
  return list[0];
}
async function attach(match) {
  const target = await pickTarget(match);
  if (!target.webSocketDebuggerUrl) throw new Error(`Target ${target.id} has no page WebSocket URL. Enable remote debugging locally.`);
  const c = new CDP(target.webSocketDebuggerUrl);
  await c.open();
  return { c, target };
}
async function wake(c) {
  await c.send('Page.enable');
  await c.send('Page.setWebLifecycleState', { state: 'active' });
  await c.send('Emulation.setFocusEmulationEnabled', { enabled: true });
}
async function visibility(c) {
  const r = await c.send('Runtime.evaluate', { expression: '({visibilityState:document.visibilityState,hasFocus:document.hasFocus(),url:location.href})', returnByValue: true });
  return r.result?.value ?? null;
}
function printResult(value) {
  if (typeof value === 'string') console.log(value);
  else console.log(JSON.stringify(value, null, 2));
}
function describeError(details) {
  if (!details) return 'Unknown evaluation error';
  return `${details.text || 'Evaluation error'}${details.exception?.description ? `: ${details.exception.description}` : ''}`;
}
async function evaluate(c, expression, { awaitPromise = false, userGesture = false } = {}) {
  const r = await c.send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise, userGesture }, opts.timeout);
  if (r.exceptionDetails) throw new Error(describeError(r.exceptionDetails));
  return r.result || {};
}

const modifierBits = { alt: 1, ctrl: 2, meta: 4, shift: 8 };
function modifiersFrom(text) {
  let mask = 0;
  for (const part of String(text || '').split(',').map(s => s.trim().toLowerCase()).filter(Boolean)) {
    if (!(part in modifierBits)) throw new Error(`Unknown modifier: ${part}. Use ctrl, shift, alt, meta.`);
    mask |= modifierBits[part];
  }
  return mask;
}
const namedKeys = {
  Enter: { code: 'Enter', vk: 13, text: '\r' }, Tab: { code: 'Tab', vk: 9 },
  Escape: { code: 'Escape', vk: 27, alias: 'Esc' }, Backspace: { code: 'Backspace', vk: 8 },
  Delete: { code: 'Delete', vk: 46 }, Space: { code: 'Space', vk: 32, text: ' ' },
  ArrowUp: { code: 'ArrowUp', vk: 38 }, ArrowDown: { code: 'ArrowDown', vk: 40 },
  ArrowLeft: { code: 'ArrowLeft', vk: 37 }, ArrowRight: { code: 'ArrowRight', vk: 39 },
  Home: { code: 'Home', vk: 36 }, End: { code: 'End', vk: 35 },
  PageUp: { code: 'PageUp', vk: 33 }, PageDown: { code: 'PageDown', vk: 34 },
  F5: { code: 'F5', vk: 116 }, F12: { code: 'F12', vk: 123 }
};
function keyInfo(name) {
  if (namedKeys[name]) return { key: name, ...namedKeys[name] };
  for (const [k, v] of Object.entries(namedKeys)) if (v.alias === name) return { key: k, ...v };
  if (name.length === 1) {
    const ch = name;
    const upper = ch.toUpperCase();
    if (/^[a-z]$/i.test(ch)) return { key: ch, code: `Key${upper}`, vk: upper.charCodeAt(0), text: ch };
    if (/^[0-9]$/.test(ch)) return { key: ch, code: `Digit${ch}`, vk: ch.charCodeAt(0), text: ch };
    return { key: ch, code: '', vk: 0, text: ch };
  }
  throw new Error(`Unsupported key name: ${name}. Use Enter/Tab/Escape/ArrowDown/single character, etc.`);
}
async function pressKey(c, name, modifierMask = 0) {
  const info = keyInfo(name);
  const base = { key: info.key, code: info.code || undefined, windowsVirtualKeyCode: info.vk || undefined, nativeVirtualKeyCode: info.vk || undefined, modifiers: modifierMask };
  await c.send('Input.dispatchKeyEvent', { type: 'keyDown', ...base, ...(info.text && !modifierMask ? { text: info.text, unmodifiedText: info.text } : {}) });
  await c.send('Input.dispatchKeyEvent', { type: 'keyUp', ...base });
}

async function main() {
  if (command === 'version') {
    const v = await httpJSON('GET', '/json/version');
    printResult(opts.json ? v : `${v.Browser || 'Chromium'} | ${v['Protocol-Version'] || ''} | ${v.webSocketDebuggerUrl || ''}`);
    return;
  }
  if (command === 'list') {
    const list = await pages(opts.match);
    if (opts.json) { printResult(list); return; }
    if (!list.length) { console.log('(no matching page targets)'); return; }
    for (const t of list) console.log(`${t.id}\t${(t.title || '').slice(0, 60)}\t${(t.url || '').slice(0, 180)}`);
    return;
  }
  if (command === 'new') {
    const rawUrl = positional[0];
    if (!rawUrl) throw new Error('new needs URL');
    const created = await httpJSON('PUT', `/json/new?${encodeURIComponent(rawUrl)}`);
    printResult(opts.json ? created : `${created.id}\t${created.url || rawUrl}`);
    return;
  }
  if (command === 'close') {
    const id = positional[0] || opts.id;
    if (!id) throw new Error('close needs TARGET_ID (from list)');
    console.log(await httpText('GET', `/json/close/${encodeURIComponent(id)}`));
    return;
  }
  if (command === 'wake') {
    const { c, target } = await attach(opts.match);
    try { await wake(c); await sleep(150); printResult({ target: target.id, ...(await visibility(c)) }); } finally { c.close(); }
    return;
  }
  if (command === 'eval') {
    if (!opts.file && !opts.expr && positional.length) {
      const candidate = positional.join(' ');
      if (fs.existsSync(candidate)) opts.file = candidate; else opts.expr = candidate;
    }
    if (!opts.file && !opts.expr) throw new Error('eval needs --file PATH, --expr JS, or a positional file/expression');
    if (opts.file && opts.expr) throw new Error('Use either --file or --expr, not both');
    const expression = opts.file ? fs.readFileSync(opts.file, 'utf8') : opts.expr;
    const { c } = await attach(opts.match);
    try {
      await wake(c);
      await c.send('Runtime.enable');
      await sleep(80);
      const remote = await evaluate(c, expression, { awaitPromise: Boolean(opts.await), userGesture: Boolean(opts['user-gesture']) });
      if (Object.prototype.hasOwnProperty.call(remote, 'value')) printResult(remote.value); else printResult(remote.description || remote);
    } finally { c.close(); }
    return;
  }
  if (command === 'send') {
    if (!opts.method) throw new Error('send needs --method');
    let params = {};
    if (opts['params-json']) { try { params = JSON.parse(opts['params-json']); } catch (e) { throw new Error(`Invalid --params-json: ${e.message}`); } }
    const { c } = await attach(opts.match);
    try { if (opts.wake) await wake(c); printResult(await c.send(opts.method, params)); } finally { c.close(); }
    return;
  }
  if (command === 'click') {
    const x = Number(positional[0]), y = Number(positional[1]);
    if (!Number.isFinite(x) || !Number.isFinite(y)) throw new Error('click needs X Y in CSS pixels');
    const button = String(opts.button || 'left').toLowerCase();
    if (!['left', 'right', 'middle'].includes(button)) throw new Error('--button must be left, right or middle');
    const count = Number.isInteger(opts.count) ? opts.count : 1;
    if (count < 1 || count > 3) throw new Error('--count must be 1..3');
    const modifiers = modifiersFrom(opts.modifiers);
    const buttonsMask = { left: 1, right: 2, middle: 4 }[button];
    const { c } = await attach(opts.match);
    try {
      await wake(c); await sleep(120);
      await c.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x, y, modifiers });
      for (let n = 1; n <= count; n++) {
        await c.send('Input.dispatchMouseEvent', { type: 'mousePressed', x, y, button, buttons: buttonsMask, clickCount: n, modifiers });
        await sleep(30);
        await c.send('Input.dispatchMouseEvent', { type: 'mouseReleased', x, y, button, buttons: 0, clickCount: n, modifiers });
        if (n < count) await sleep(50);
      }
      if (opts.wait) await sleep(opts.wait); else await sleep(120);
      printResult({ dispatched: true, action: 'click', x, y, button, count, ...(await visibility(c)) });
    } finally { c.close(); }
    return;
  }
  if (command === 'type') {
    const text = positional.length ? positional.join(' ') : opts.text;
    if (typeof text !== 'string') throw new Error('type needs TEXT');
    const { c } = await attach(opts.match);
    try {
      await wake(c); await c.send('Runtime.enable'); await sleep(100);
      if (opts.selector) {
        const sel = cssStr(opts.selector);
        const expr = `(() => { const el = document.querySelector(${sel}); if (!el) return {ok:false,reason:'selector-not-found'}; el.scrollIntoView({block:'center',inline:'center'}); el.focus(); const r = el.getBoundingClientRect(); return {ok:true,x:r.x,y:r.y,w:r.width,h:r.height,tag:el.tagName,type:(el.type||'').toLowerCase(),focused:document.activeElement===el}; })()`;
        const focusRes = (await evaluate(c, expr)).value;
        if (!focusRes || !focusRes.ok) throw new Error(`Selector not found: ${opts.selector}`);
        await sleep(80);
        if (opts.clear) {
          const isMac = process.platform === 'darwin' ? 4 : 2; // meta on macOS, ctrl elsewhere
          await pressKey(c, 'a', isMac);
          await pressKey(c, 'Backspace', 0);
          await sleep(40);
        }
      } else if (opts.clear) {
        await pressKey(c, 'a', process.platform === 'darwin' ? 4 : 2);
        await pressKey(c, 'Backspace', 0);
      }
      await c.send('Input.insertText', { text });
      await sleep(opts.wait || 120);
      const state = (await evaluate(c, `(() => { const el = document.activeElement; if (!el) return {active:null}; return {tag:el.tagName,type:(el.type||'').toLowerCase(),id:el.id||'',chars:(el.value!==undefined?String(el.value):String(el.innerText||'')).length}; })()`)).value;
      printResult({ dispatched: true, action: 'type', chars: [...text].length, focused: state });
    } finally { c.close(); }
    return;
  }
  if (command === 'key') {
    const name = positional[0] || opts.key;
    if (!name) throw new Error('key needs a key name such as Enter or Tab');
    const modifiers = modifiersFrom(opts.modifiers);
    const { c } = await attach(opts.match);
    try { await wake(c); await sleep(100); await pressKey(c, name, modifiers); await sleep(opts.wait || 150); printResult({ dispatched: true, action: 'key', key: name }); } finally { c.close(); }
    return;
  }
  if (command === 'scroll') {
    const x = Number(positional[0]), y = Number(positional[1]), deltaY = Number(positional[2]);
    if (![x, y, deltaY].every(Number.isFinite)) throw new Error('scroll needs X Y DELTA_Y');
    const deltaX = Number.isFinite(opts['delta-x']) ? opts['delta-x'] : 0;
    const modifiers = modifiersFrom(opts.modifiers);
    const { c } = await attach(opts.match);
    try {
      await wake(c); await sleep(100);
      await c.send('Input.dispatchMouseEvent', { type: 'mouseWheel', x, y, deltaX, deltaY, modifiers });
      await sleep(opts.wait || 250);
      printResult({ dispatched: true, action: 'scroll', x, y, deltaX, deltaY });
    } finally { c.close(); }
    return;
  }
  if (command === 'shot') {
    const outRaw = opts.out || positionals0();
    if (!outRaw) throw new Error('shot needs --out PATH (or positional output path)');
    const { c } = await attach(opts.match);
    try {
      if (opts.wake) { await wake(c); await sleep(100); }
      await c.send('Page.enable');
      const params = { format: 'png', fromSurface: true, captureBeyondViewport: Boolean(opts.full) };
      if (opts.full) {
        const m = await c.send('Page.getLayoutMetrics');
        const size = m.cssContentSize || m.contentSize;
        if (size && size.width > 0 && size.height > 0) params.clip = { x: 0, y: 0, width: size.width, height: size.height, scale: 1 };
      }
      const r = await c.send('Page.captureScreenshot', params);
      const out = path.resolve(outRaw);
      fs.mkdirSync(path.dirname(out), { recursive: true });
      fs.writeFileSync(out, Buffer.from(r.data, 'base64'));
      printResult({ saved: out, bytes: fs.statSync(out).size });
    } finally { c.close(); }
    return;
  }
  if (command === 'upload') {
    let selector = opts.selector, fileArg = opts.file;
    if ((!selector || !fileArg) && positional.length >= 2) { selector = selector || positional[0]; fileArg = fileArg || positional[1]; }
    if (!selector || !fileArg) throw new Error('upload needs --selector CSS and --file PATH (or SELECTOR PATH positionals)');
    const file = path.resolve(fileArg);
    if (!fs.existsSync(file)) throw new Error(`File not found: ${file}`);
    const { c } = await attach(opts.match);
    try {
      await wake(c);
      await c.send('DOM.enable');
      const doc = await c.send('DOM.getDocument', { depth: 0 });
      const node = await c.send('DOM.querySelector', { nodeId: doc.root.nodeId, selector });
      if (!node.nodeId) throw new Error(`Selector not found: ${selector}`);
      await c.send('DOM.setFileInputFiles', { nodeId: node.nodeId, files: [file] });
      await sleep(100);
      const info = (await evaluate(c, `(() => { const el=document.querySelector(${cssStr(selector)}); return el ? Array.from(el.files||[]).map(f=>({name:f.name,size:f.size})) : null; })()`)).value;
      console.log(JSON.stringify({ ok: true, selector, inputFiles: info, reminder: 'DOM.files is not proof the site accepted the upload; verify visible filename/state.' }));
    } finally { c.close(); }
    return;
  }
  throw new Error(`Unknown command: ${command}`);
}

function positionals0() { return positional[0]; }

main().catch(err => die(err?.message || err));
