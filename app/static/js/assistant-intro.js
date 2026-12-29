/* 小助手到每一頁先介紹（12-14）：字在 app/services/assistant_pages.py，由 partials/assistant.html 印出來。
   - 泡泡一句一句出現，最後問「請問你有什麼想問的嗎？」；按「我想問」打開小助手，完整介紹和可以點的問題都在裡面。
   - 同一個分頁裡，每頁只跳一次；按兩次「不用」之後就不再主動跳，點小助手仍看得到介紹。
   - 優先放在不蓋住按鈕和標題的地方；整頁都是按鈕（例如畢業門檻的積木）就放在蓋住最少的位置。
   - 點泡泡以外的地方、捲動、或 15 秒沒理它，就自己收起來，不擋住操作。 */
(() => {
  const root = document.querySelector('[data-assistant]');
  const intro = root && root.querySelector('[data-assistant-intro]');
  const launcher = root && root.querySelector('.assistant__toggle');
  if (!intro || !launcher || !intro.hasAttribute('data-bubble')) return;
  const user = root.dataset.user || '';
  const seenKey = `assistant-intro:${user}:${intro.dataset.pageKey}`;
  const noKey = `assistant-intro-no:${user}`;
  const read = (store, key) => { try { return store.getItem(key); } catch (e) { return null; } };
  const write = (store, key, value) => { try { store.setItem(key, value); } catch (e) { /* 存不了也沒關係 */ } };
  if (read(sessionStorage, seenKey) || Number(read(localStorage, noKey) || 0) >= 2) return;

  // 手機學生頁的小助手收在底部中間的資料夾鈕裡，沒有圓圈，泡泡就從那顆鈕上方出來
  const seen = (el) => Boolean(el && el.getClientRects().length);
  const anchor = () => [launcher, document.querySelector('[data-v3-files]')].find(seen);
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let bubble = null, scrollStart = 0, watcher = null, timer = 0;
  const place = () => { if (bubble && !window.placeAssistantBubble(bubble, true, anchor())) close(); };
  const outside = (event) => { if (bubble && !bubble.contains(event.target)) close(); };
  const later = () => { clearTimeout(timer); timer = setTimeout(close, 15000); };
  const onScroll = () => { if (Math.abs(scrollY - scrollStart) > 24) close(); };
  function close() {
    if (!bubble) return;
    bubble.remove();
    bubble = null;
    watcher.disconnect();
    clearTimeout(timer);
    document.removeEventListener('pointerdown', outside);
    removeEventListener('resize', place);
    removeEventListener('scroll', onScroll);
  }
  const line = (text, order, extra = '') => {
    const p = document.createElement('p');
    p.className = `as-intro__line ${extra}`;
    p.textContent = text;
    if (order && !calm) {
      p.classList.add('is-wait');
      setTimeout(() => p.classList.remove('is-wait'), order * 450);
    }
    return p;
  };
  const build = (texts, anyway = false) => {
    const box = document.createElement('div');
    box.className = 'tour-invite tour-invite--assistant as-intro';
    box.setAttribute('role', 'group');
    box.setAttribute('aria-label', '小助手介紹這一頁');
    box.append(line(intro.querySelector('b').textContent, 0, 'as-intro__name'));
    texts.forEach((text, i) => box.append(line(text, i + 1)));
    box.append(line(intro.querySelector('[data-intro-closing]').textContent, texts.length + 1, 'as-intro__ask'));
    box.insertAdjacentHTML('beforeend', '<span class="tour-invite__actions"><button type="button" class="tour-invite__go">我想問</button>'
      + '<button type="button" class="tour-invite__no">不用</button></span>');
    box.style.visibility = 'hidden';
    document.body.append(box);
    if (window.placeAssistantBubble(box, anyway, anchor())) { box.style.visibility = ''; return box; }
    box.remove();
    return null;
  };
  const show = () => {
    // 導覽邀請、導覽或其他視窗開著時不要疊上去；小助手入口看不到時也不跳
    if (bubble || root.classList.contains('is-open') || !anchor()
      || document.querySelector('.tour, .tour-invite, .tour-where, dialog[open], [data-return]')) return;
    const lines = [...intro.querySelectorAll('[data-intro-line]')].map((p) => p.textContent);
    bubble = build(lines) || build(lines.slice(0, 1)) || build(lines, true);  // 空間不夠就只說第一句，再不行就放蓋住最少的地方
    if (!bubble) return;
    write(sessionStorage, seenKey, '1');
    scrollStart = scrollY;
    watcher = new MutationObserver(place);
    watcher.observe(launcher, { attributes: true, attributeFilter: ['style'] });
    addEventListener('resize', place);
    addEventListener('scroll', onScroll, { passive: true });
    document.addEventListener('pointerdown', outside);
    later();
    bubble.addEventListener('pointerenter', () => clearTimeout(timer));
    bubble.addEventListener('pointerleave', later);
    bubble.addEventListener('focusin', () => clearTimeout(timer));
    bubble.querySelector('.tour-invite__go').addEventListener('click', () => {
      close();
      intro.parentElement.append(intro);  // 有舊對話時，介紹移到最下面才看得到
      root.dispatchEvent(new CustomEvent('assistant-set-open', { detail: true }));
    });
    bubble.querySelector('.tour-invite__no').addEventListener('click', () => {
      close();
      anchor()?.focus({ preventScroll: true });
      write(localStorage, noKey, String(Number(read(localStorage, noKey) || 0) + 1));
    });
  };
  root.addEventListener('assistant-visibility', (event) => { if (event.detail) close(); });
  const begin = () => {
    if (!window.placeAssistantBubble) return;
    // 泡泡的外觀在 tour.css，用到才載入；載完才量得出大小
    const probe = document.createElement('div');
    window.placeAssistantBubble(probe);
    const css = document.getElementById('tour-v2-css');
    if (css && !css.sheet) css.addEventListener('load', show, { once: true }); else show();
  };
  addEventListener('load', () => setTimeout(begin, 1400));  // 等頁面動畫和導覽邀請先定下來
})();
