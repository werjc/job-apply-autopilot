/*
 * Read-only page probe for job-application pages.
 * Inject as a JS expression, e.g.:
 *   node scripts/cdp.mjs eval --match jobs.example.com --file scripts/page-probe.js --wake
 * It never clicks, types, scrolls or submits. It reports DOM structure, labels, control
 * types, visibility, approximate coordinates, buttons and verification signals so an agent
 * can plan the next step. Output can contain form values: do not commit probe output.
 */
(() => {
  const norm = s => String(s == null ? '' : s).replace(/\s+/g, ' ').trim();
  const clip = (s, n) => { s = norm(s); return s.length > n ? s.slice(0, n) + '…' : s; };

  function allElements(root, out = [], limit = 6000) {
    if (!root || out.length >= limit) return out;
    const kids = root.children || root.querySelectorAll ? Array.from(root.children || []) : [];
    for (const el of kids) {
      out.push(el);
      if (out.length >= limit) break;
      if (el.shadowRoot) allElements(el.shadowRoot, out, limit);
      if (el.children && el.children.length) allElements(el, out, limit);
    }
    return out;
  }

  function firstLabelText(container, control) {
    // Find the first non-empty text node in the form row, skipping the control subtree.
    let found = '';
    const visit = node => {
      if (found || !node) return;
      if (node === control) return;
      if (node.nodeType === 3) {
        const t = norm(node.nodeValue);
        if (t && !/^[*＊:：]+$/.test(t)) found = t;
        return;
      }
      if (node.nodeType !== 1) return;
      const tag = node.tagName;
      if (/^(SCRIPT|STYLE|OPTION|SELECT|TEXTAREA|INPUT|SVG|BUTTON)$/.test(tag)) return;
      if (node === container ? false : node.contains && node.contains(control)) return;
      for (const ch of Array.from(node.childNodes || [])) { visit(ch); if (found) return; }
    };
    for (const ch of Array.from(container.childNodes || [])) { visit(ch); if (found) break; }
    return found;
  }

  function findLabel(el) {
    let t = '';
    let source = '';
    try { if (el.labels && el.labels.length) { t = norm(el.labels[0].innerText || el.labels[0].textContent); source = 'label'; } } catch {}
    if (!t && el.getAttribute && el.getAttribute('aria-label')) { t = norm(el.getAttribute('aria-label')); source = 'aria-label'; }
    if (!t && el.getAttribute && el.getAttribute('aria-labelledby')) {
      const ids = el.getAttribute('aria-labelledby').split(/\s+/);
      const root = el.getRootNode ? el.getRootNode() : document;
      t = norm(ids.map(id => root.getElementById ? (root.getElementById(id)?.innerText || '') : '').join(' '));
      if (t) source = 'aria-labelledby';
    }
    if (!t) {
      const item = el.closest && el.closest([
        '.form-item', '[class*="form-item"]', '.ant-form-item', '.el-form-item', '.layui-form-item',
        '.form-group', '.form-row', '.field', '[class*="formItem"]', '[class*="form-group"]'
      ].join(','));
      if (item) {
        for (const sel of ['.ant-form-item-label', '.el-form-item__label', '[class*="form-label"]', '[class*="field-label"]', 'label']) {
          const lab = item.querySelector(sel);
          if (lab) { const v = norm(lab.innerText || lab.textContent); if (v) { t = v; source = 'row-label'; break; } }
        }
        if (!t) { t = firstLabelText(item, el); if (t) source = 'row-text'; }
      }
    }
    if (!t && el.closest) { const lab = el.closest('label'); if (lab) { t = norm(lab.innerText || lab.textContent); if (t) source = 'closest-label'; } }
    if (!t && el.parentElement) { const prev = el.parentElement; const txt = norm(prev.innerText || ''); if (txt && txt.length <= 60) { t = txt; source = 'parent-text'; } }
    return { label: clip(t.replace(/^[*＊]\s*/, '').replace(/\s*[*＊]$/, ''), 100), labelSource: source };
  }

  function describe(el) {
    const r = el.getBoundingClientRect();
    let display = '', visibility = '';
    try { const cs = getComputedStyle(el); display = cs.display; visibility = cs.visibility; } catch {}
    const visible = r.width > 0 && r.height > 0 && display !== 'none' && visibility !== 'hidden' && visibility !== 'collapse';
    return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height), cx: Math.round(r.x + r.width / 2), cy: Math.round(r.y + r.height / 2), visible, onScreen: visible && r.bottom > 0 && r.right > 0 && r.top < window.innerHeight && r.left < window.innerWidth };
  }

  function classes(el) { return clip((el.className && typeof el.className === 'string') ? el.className : (el.getAttribute && el.getAttribute('class')) || '', 140); }

  const elements = allElements(document, [], 5000);
  const controlTags = new Set(['INPUT', 'TEXTAREA', 'SELECT', 'BUTTON']);
  const controls = elements.filter(el => {
    const tag = el.tagName;
    if (tag === 'INPUT') return !/^(hidden|submit|button|reset|image)$/i.test(el.type || 'text');
    if (tag === 'TEXTAREA' || tag === 'SELECT') return true;
    if (el.isContentEditable) return true;
    const role = (el.getAttribute && el.getAttribute('role')) || '';
    return /^(textbox|combobox|checkbox|radio|switch|spinbutton|listbox)$/.test(role);
  }).slice(0, 220);

  const fields = controls.map(el => {
    const tag = el.tagName.toLowerCase();
    const type = tag === 'input' ? (el.type || 'text').toLowerCase() : (el.getAttribute('role') || (el.isContentEditable ? 'contenteditable' : tag));
    const { label, labelSource } = findLabel(el);
    const placeholder = el.getAttribute('placeholder') || el.getAttribute('data-placeholder') || '';
    const box = describe(el);
    let value = '';
    if (tag === 'select') value = clip(el.selectedOptions && el.selectedOptions[0] ? el.selectedOptions[0].textContent : el.value, 80);
    else if ((el.type || '').toLowerCase() === 'password') value = el.value ? '<redacted>' : '';
    else if ((el.type || '').toLowerCase() === 'file') value = clip(Array.from(el.files || []).map(f => f.name).join(', '), 120);
    else if (type === 'checkbox' || type === 'radio') value = Boolean(el.checked);
    else value = clip(el.value !== undefined ? el.value : (el.innerText || el.textContent || ''), 100);
    const row = el.closest && el.closest('.form-item,[class*="form-item"],.ant-form-item,.el-form-item,.form-group,.layui-form-item,[class*="formItem"]');
    const requiredHint = Boolean(el.required || el.getAttribute('aria-required') === 'true' || (row && (/\*/.test(firstLabelText(row, el)) || row.className && /required/i.test(row.className)))) || Boolean(el.getAttribute && el.getAttribute('required') !== null);
    const item = { label, labelSource, kind: type, value, name: clip(el.getAttribute('name') || '', 60), id: clip(el.id || '', 60), placeholder: clip(placeholder, 80), requiredHint, disabled: Boolean(el.disabled || el.getAttribute('aria-disabled') === 'true'), readOnly: Boolean(el.readOnly || el.getAttribute('aria-readonly') === 'true'), autocomplete: clip(el.getAttribute('autocomplete') || '', 30), ...box, tag, cls: classes(el) };
    if (tag === 'select') item.options = Array.from(el.options || []).slice(0, 40).map(o => ({ text: clip(o.textContent, 60), value: clip(o.value, 60), disabled: o.disabled }));
    if (el.getAttribute('role')) item.role = el.getAttribute('role');
    return item;
  });

  const buttons = elements.filter(el => {
    if (el.tagName === 'BUTTON') return true;
    if (el.tagName === 'INPUT' && /^(submit|button|reset|image)$/i.test(el.type || '')) return true;
    if (el.getAttribute && el.getAttribute('role') === 'button') return true;
    if (el.tagName === 'A' && el.getAttribute && el.getAttribute('href') !== null) { const t = norm(el.innerText || el.textContent); return t.length <= 30 && /(投递|申请|提交|登录|注册|验证码|暂存|保存|下一步|上传|返回|确定|确认|下一|立即)/.test(t); }
    return false;
  }).map(el => ({ tag: el.tagName.toLowerCase(), text: clip(el.tagName === 'INPUT' ? (el.value || el.type) : (el.innerText || el.textContent || el.getAttribute('aria-label') || el.getAttribute('title')), 80), type: (el.getAttribute('type') || '').toLowerCase(), id: clip(el.id || '', 60), cls: classes(el), disabled: Boolean(el.disabled || el.getAttribute('aria-disabled') === 'true'), ...describe(el) })).filter(b => b.text || b.id).slice(0, 120);

  const frames = Array.from(document.querySelectorAll('iframe')).map(f => ({ src: clip(f.getAttribute('src') || '', 220), title: clip(f.getAttribute('title') || '', 60), id: cls(f), visible: describe(f).visible }));
  const bodyText = norm(document.body ? document.body.innerText : '');
  const signals = [];
  const tests = [
    ['geetest', '.geetest_panel,.geetest_holder,[class*="geetest"],iframe[src*="geetest"]'],
    ['captcha', '[class*="captcha"],[id*="captcha"],[class*="Captcha"],iframe[src*="captcha"],iframe[src*="verifycenter"],iframe[src*="turing"]'],
    ['dialog', '[role="dialog"],[class*="modal"],[class*="dialog"],[class*="popup"]'],
    ['antd', '.ant-btn,.ant-select,.ant-form,.ant-modal'],
    ['element-ui', '.el-button,.el-select,.el-form'],
    ['phoenix/beisen', '.phoenix-select,.phoenix-button,.phoenix-calendar,.form-item'],
    ['layui', '.layui-form,.layui-btn'],
    ['moka', '[class*="moka"],[class*="Moka"]'],
    ['feishu', '[class*="byted"],iframe[src*="rmc.bytedance"],iframe[src*="feishu"]']
  ];
  for (const [name, sel] of tests) { try { const n = document.querySelectorAll(sel).length; if (n) signals.push({ name, count: n }); } catch {} }
  const textSignals = ['请登录', '登录/注册', '立即投递', '已投递', '已提交', '投递成功', '提交成功', '感谢您投递', '验证码', '人机验证', '拖动滑块', '请完成安全验证', '保存草稿', '暂无简历', '选择文件', '上传简历'].filter(t => bodyText.includes(t));
  const forms = Array.from(document.querySelectorAll('form')).map(f => ({ action: clip(f.getAttribute('action') || '', 120), method: (f.getAttribute('method') || 'get').toLowerCase(), cls: classes(f), fields: f.querySelectorAll('input,select,textarea').length }));

  return {
    url: location.href,
    title: document.title,
    readyState: document.readyState,
    visibilityState: document.visibilityState,
    hasFocus: document.hasFocus(),
    viewport: { w: window.innerWidth, h: window.innerHeight, scrollY: Math.round(window.scrollY), dpr: window.devicePixelRatio || 1 },
    counts: { forms: forms.length, fields: fields.length, buttons: buttons.length, iframes: frames.length, totalElementsScanned: elements.length },
    signals, textSignals, forms, frames,
    fields, buttons,
    bodyText: clip(bodyText, 1400)
  };
})()
