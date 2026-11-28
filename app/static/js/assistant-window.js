/* 小助手入口位置、置中視窗與鍵盤操作；不改提問及待辦資料流程。 */
document.querySelectorAll('[data-assistant]').forEach((root) => {
  const launcher = root.querySelector('.assistant__toggle');
  const panel = root.querySelector('.assistant__panel');
  const overlay = root.querySelector('[data-assistant-overlay]');
  if (!launcher || !panel || !overlay) return;
  const key = `assistant-position:${root.dataset.user || ''}`;
  let position = { side: 'right', y: 1 }, drag = null, suppressClick = false;
  let inertBefore = [], shown = false;
  try {
    const saved = JSON.parse(localStorage.getItem(key) || 'null');
    if (saved && ['left', 'right'].includes(saved.side) && Number.isFinite(saved.y)) {
      position = { side: saved.side, y: Math.min(1, Math.max(0, saved.y)) };
    }
  } catch (_) { /* 儲存不可用時保留預設位置。 */ }
  const save = () => { try { localStorage.setItem(key, JSON.stringify(position)); } catch (_) {} };
  const bounds = () => {
    const header = document.querySelector('.masthead, .topbar');
    // 自傳頁另有一條隱藏的分頁列（bio-mobile-bottom-bar），要找「看得到的那條」，否則小助手會蓋住分頁列（設計評審 S8）
    // 新版版面（11-28）的底部列是 .v3-tabbar
    const tabs = [...document.querySelectorAll('.sv2-tabbar, .v3-tabbar')].find((el) => getComputedStyle(el).display !== 'none') || null;
    const tabRect = tabs && tabs.getBoundingClientRect();
    const top = Math.max(12, header ? header.getBoundingClientRect().bottom + 12 : 12);
    // 分頁列往下捲縮成左下一顆（is-min）時，右側的空間讓出來，小助手可以拖到底（2026-11-25 使用者實測下不去）
    const tabsShown = tabRect && getComputedStyle(tabs).display !== 'none';
    const minimized = tabs && (tabs.classList.contains('is-min') || tabs.classList.contains('is-hidden')) && position.side === 'right';
    let bottom = tabsShown && !minimized ? tabRect.top - 12 : innerHeight - 16;
    // 11-29：電腦版側欄固定在畫面左或右邊時，小助手停在側欄旁邊，不要躲到側欄底下（使用者：選單換到右邊，我的 AI 就不見了）
    let edgeLeft = 12, edgeRight = innerWidth - 12;
    const sidebar = document.querySelector('#staff-sidebar');
    if (sidebar && innerWidth > 900 && getComputedStyle(sidebar).display !== 'none') {
      const s = sidebar.getBoundingClientRect();
      if (s.width > 0 && s.width < innerWidth * 0.6 && s.right > 0 && s.left < innerWidth) {
        if (s.left + s.width / 2 > innerWidth / 2) edgeRight = Math.min(edgeRight, s.left - 12);
        else edgeLeft = Math.max(edgeLeft, s.right + 12);
      }
    }
    // 新版版面電腦版右下角有「我的檔案」浮動鈕：小助手停在它上面，不要疊在一起
    const files = document.querySelector('.v3-files');
    if (files && position.side === 'right' && getComputedStyle(files).display !== 'none') {
      const r = files.getBoundingClientRect();
      if (r.right > edgeRight - 120) bottom = Math.min(bottom, r.top - 12);
    }
    return { top, max: Math.max(top, bottom - launcher.offsetHeight), width: launcher.offsetWidth, edgeLeft, edgeRight };
  };
  const place = () => {
    const b = bounds();
    const left = position.side === 'left' ? b.edgeLeft : Math.max(b.edgeLeft, b.edgeRight - b.width);
    Object.assign(launcher.style, { left: `${left}px`, right: 'auto', top: `${b.top + position.y * (b.max - b.top)}px`, bottom: 'auto' });
  };
  const viewport = () => {
    const v = window.visualViewport;
    overlay.style.setProperty('--as-vh', `${v ? v.height : innerHeight}px`);
    overlay.style.setProperty('--as-vw', `${v ? v.width : innerWidth}px`);
    overlay.style.setProperty('--as-top', `${v ? v.offsetTop : 0}px`);
    overlay.style.setProperty('--as-left', `${v ? v.offsetLeft : 0}px`);
    // 手機鍵盤打開時可視高度很小：收起捷徑列與說明、視窗貼滿，讓對話區多一點空間（2026-11-25 使用者實測太擠）
    root.classList.toggle('as-compact', (v ? v.height : innerHeight) < 560);
    if (!drag && !root.classList.contains('is-open')) place();
  };
  // 手機底部分頁列由 student-v2.js 稍後才插入：它出現（或整頁載入完）後重新量一次，入口才不會蓋住第五個分頁（P-07）
  const replace = () => { if (!drag && !root.classList.contains('is-open')) place(); };
  // 11-29：底部列收起／出現有 0.28 秒滑動動畫，剛換 class 時量到的還是滑動中的位置（往上滑時會把小幫手放到底部列後面，看起來不見了），
  // 所以動畫結束後再量一次
  let settle = 0;
  const replaceSettled = () => { replace(); clearTimeout(settle); settle = setTimeout(replace, 360); };
  const watchTabs = (bar) => new MutationObserver(replaceSettled).observe(bar, { attributes: true, attributeFilter: ['class'] });
  new MutationObserver((records) => {
    records.forEach((r) => [...r.addedNodes].forEach((n) => {
      if (n.nodeType === 1 && n.matches && n.matches('.sv2-tabbar, .v3-tabbar')) { watchTabs(n); replace(); }
    }));
  }).observe(document.body, { childList: true });
  // 側欄換邊、收合、拖寬時重新對位（11-29）
  new MutationObserver(replace).observe(document.documentElement, { attributes: true, attributeFilter: ['data-sidebar', 'data-sidebar-side', 'data-sb-resized', 'style'] });
  const existingTabs = document.querySelector('.sv2-tabbar, .v3-tabbar');
  if (existingTabs) watchTabs(existingTabs);
  window.addEventListener('load', replace);
  launcher.style.touchAction = 'none';
  launcher.addEventListener('pointerdown', (event) => {
    if (!event.isPrimary || event.button > 0) return;
    const rect = launcher.getBoundingClientRect();
    drag = { id: event.pointerId, sx: event.clientX, sy: event.clientY, x: rect.left, y: rect.top, moved: false };
    launcher.setPointerCapture(event.pointerId);
  });
  launcher.addEventListener('pointermove', (event) => {
    if (!drag || drag.id !== event.pointerId) return;
    const dx = event.clientX - drag.sx, dy = event.clientY - drag.sy;
    if (!drag.moved && Math.hypot(dx, dy) < 8) return;
    drag.moved = true;
    const b = bounds();
    launcher.style.left = `${Math.max(b.edgeLeft, Math.min(b.edgeRight - b.width, drag.x + dx))}px`;
    launcher.style.top = `${Math.max(b.top, Math.min(b.max, drag.y + dy))}px`;
  });
  const release = (event) => {
    if (!drag || drag.id !== event.pointerId) return;
    if (drag.moved) {
      suppressClick = true;
      const b = bounds(), rect = launcher.getBoundingClientRect();
      position = { side: rect.left + rect.width / 2 < innerWidth / 2 ? 'left' : 'right', y: (rect.top - b.top) / Math.max(1, b.max - b.top) };
      save(); place();
      setTimeout(() => { suppressClick = false; }, 0);
    }
    drag = null;
  };
  launcher.addEventListener('pointerup', release);
  launcher.addEventListener('pointercancel', release);
  launcher.addEventListener('click', (event) => {
    if (suppressClick) { event.preventDefault(); event.stopImmediatePropagation(); suppressClick = false; }
  }, true);
  root.querySelector('[data-assistant-reset]').addEventListener('click', () => {
    position = { side: 'right', y: 1 }; save();
    root.dispatchEvent(new CustomEvent('assistant-set-open', { detail: false }));
  });
  const expand = root.querySelector('[data-assistant-expand]');
  expand.addEventListener('click', () => {
    const enlarged = root.classList.toggle('is-enlarged');
    expand.setAttribute('aria-pressed', String(enlarged));
    expand.setAttribute('aria-label', enlarged ? '還原視窗' : '放大視窗');
    expand.title = enlarged ? '還原視窗' : '放大視窗';
  });
  overlay.addEventListener('click', (event) => {
    if (event.target === overlay) root.dispatchEvent(new CustomEvent('assistant-set-open', { detail: false }));
  });
  root.addEventListener('assistant-visibility', (event) => {
    const open = Boolean(event.detail);
    // 已開啟時再收到開啟（例如點建議問題）不可重記背景狀態，否則關閉後整頁會一直無法操作。
    if (open === shown) return;
    shown = open;
    overlay.hidden = !open;
    if (open) {
      inertBefore = [...document.body.children].filter(e => e !== root && !e.contains(root) && !['SCRIPT', 'STYLE', 'LINK'].includes(e.tagName)).map(e => [e, e.inert]);
      inertBefore.forEach(([e]) => { e.inert = true; });
      viewport();
      root.querySelector('textarea').focus({ preventScroll: true });
    } else {
      inertBefore.forEach(([e, value]) => { e.inert = value; }); inertBefore = [];
      place();
      // Safari 點按鈕不會給焦點；只要焦點留在視窗內或掉到頁面本體，就交回入口。
      const active = document.activeElement;
      if (!active || active === document.body || root.contains(active)) launcher.focus({ preventScroll: true });
    }
  });
  panel.addEventListener('keydown', (event) => {
    if (event.key !== 'Tab') return;
    const items = [...panel.querySelectorAll('a[href], button, textarea, input:not([type=hidden])')].filter(e => !e.disabled && e.getClientRects().length);
    if (!items.length) { event.preventDefault(); panel.focus(); return; }
    const first = items[0], last = items[items.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  });
  addEventListener('resize', viewport);
  if (window.visualViewport) { window.visualViewport.addEventListener('resize', viewport); window.visualViewport.addEventListener('scroll', viewport); }
  // 點輸入框（手機會跳出鍵盤）後，把對話捲到最新一則，打字時看得到前文
  const box = root.querySelector('textarea'), log = root.querySelector('.assistant__log');
  if (box && log) box.addEventListener('focus', () => setTimeout(() => { log.scrollTop = log.scrollHeight; }, 350));
  viewport();
});
