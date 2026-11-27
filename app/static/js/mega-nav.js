// F1（2026-11-28）：學生端主選單的大型下拉面板、手機全螢幕選單、頁內區域導覽列的開合。
// 沒有 JavaScript 時面板都保持收起，主選單的連結照常能點。
// 鍵盤：Enter／空白鍵打開，↓ 進到面板第一個連結，Esc 關閉並回到按鈕，Tab 離開面板就關。
(() => {
  const header = document.querySelector(".masthead--student");
  if (!header) return;
  const panels = [...document.querySelectorAll("[data-mega-panel]")];
  const toggles = [...document.querySelectorAll("[data-mega-toggle]")];
  const scrim = document.querySelector("[data-mega-scrim]");
  const mnavToggle = document.querySelector("[data-mnav-toggle]");
  const mmenu = document.querySelector("[data-mobile-menu]");
  const phone = window.matchMedia("(max-width: 720px)");
  const hoverable = window.matchMedia("(hover: hover) and (min-width: 721px)");
  const root = document.documentElement;
  let hoverTimer = null;

  const togglesOf = (id) => toggles.filter((t) => t.getAttribute("aria-controls") === id);
  const openPanel = () => panels.find((p) => !p.hidden);
  const visible = (el) => el.offsetParent !== null || el.getClientRects().length > 0;

  // 手機全螢幕選單是對話框：打開時背後的內容設 inert，讀螢幕軟體和 Tab 都進不去
  const behind = () => [...document.body.children].filter((el) => el !== header && !["SCRIPT", "STYLE"].includes(el.tagName));
  function setInert(on) { behind().forEach((el) => { if (on) el.setAttribute("inert", ""); else el.removeAttribute("inert"); }); }

  function showPanel(panel, open) {
    panel.hidden = !open;
    if (!open) delete panel.dataset.hover;
    togglesOf(panel.id).forEach((t) => t.setAttribute("aria-expanded", String(open)));
  }
  function syncScrim() {
    const open = !phone.matches && !!openPanel();
    if (scrim) scrim.hidden = !open;
    root.classList.toggle("mega-lock", phone.matches && (!!openPanel() || (mmenu && !mmenu.hidden)));
  }
  function closePanels(except) {
    panels.forEach((p) => { if (p !== except && !p.hidden) showPanel(p, false); });
    syncScrim();
  }
  function open(panel, byHover) {
    closePanels(panel);
    showPanel(panel, true);
    if (byHover) panel.dataset.hover = "1";  // 滑鼠滑過開的：之後點一下只是把它釘住，不關掉
    syncScrim();
  }
  function setMobileMenu(on) {
    if (!mmenu || !mnavToggle) return;
    mmenu.hidden = !on;
    mnavToggle.setAttribute("aria-expanded", String(on));
    if (!on) closePanels();
    setInert(on);
    syncScrim();
    if (on) { const first = mmenu.querySelector(".mmenu__row"); if (first) first.focus(); }
  }
  function closeAll(returnFocus) {
    const panel = openPanel();
    const trigger = panel ? (togglesOf(panel.id).find(visible) || null) : null;
    closePanels();
    if (mmenu && !mmenu.hidden && phone.matches && !panel) setMobileMenu(false);
    if (returnFocus && trigger) trigger.focus();
  }

  toggles.forEach((toggle) => {
    toggle.addEventListener("click", (event) => {
      const panel = document.getElementById(toggle.getAttribute("aria-controls"));
      if (!panel) return;
      if (!panel.hidden) {
        if (panel.dataset.hover) { delete panel.dataset.hover; return; }  // 滑鼠開的，點一下就釘住
        closePanels(); toggle.focus(); return;
      }
      open(panel);
      const first = panel.querySelector(phone.matches ? "[data-mega-back]" : "a");
      // 手機第二層（不論點的或鍵盤）焦點移到「‹ 返回」；電腦用鍵盤打開時焦點進面板第一個連結
      if (first && (phone.matches || event.detail === 0)) first.focus();
    });
    toggle.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowDown" || phone.matches) return;
      const panel = document.getElementById(toggle.getAttribute("aria-controls"));
      if (!panel) return;
      event.preventDefault();
      open(panel);
      const first = panel.querySelector("a");
      if (first) first.focus();
    });
  });

  // 頂端列裡 Tab 順序的清單（面板不算），用來讓 Tab 走出面板後接回下一個主選單項目
  const barFocusables = () => [...header.querySelectorAll(".masthead__inner a[href], .masthead__inner button:not([disabled])")].filter(visible);

  panels.forEach((panel) => {
    panel.addEventListener("click", (event) => {
      if (event.target.closest("a")) { closePanels(); if (mmenu) setMobileMenu(false); }
    });
    // 手機第二層的「‹ 返回」：回到第一層，焦點回到剛才那一列
    const back = panel.querySelector("[data-mega-back]");
    if (back) back.addEventListener("click", () => {
      const trigger = togglesOf(panel.id).find((t) => t.closest("[data-mobile-menu]"));
      closePanels();
      if (trigger) trigger.focus();
    });
    // 電腦版鍵盤：最後一個連結按 Tab 接回下一個主選單項目；第一個連結按 Shift+Tab 回到箭頭按鈕
    panel.addEventListener("keydown", (event) => {
      if (event.key !== "Tab" || phone.matches) return;
      const links = [...panel.querySelectorAll("a")].filter(visible);
      const toggle = togglesOf(panel.id).find(visible);
      if (!links.length || !toggle) return;
      if (event.shiftKey && document.activeElement === links[0]) {
        event.preventDefault();
        toggle.focus();
      } else if (!event.shiftKey && document.activeElement === links[links.length - 1]) {
        event.preventDefault();
        const bar = barFocusables();
        const next = bar[bar.indexOf(toggle) + 1];
        closePanels();
        if (next) next.focus();
      }
    });
    // 電腦版：焦點離開面板（不是回到按鈕）就收起來
    panel.addEventListener("focusout", (event) => {
      if (phone.matches || !event.relatedTarget) return;
      const trigger = togglesOf(panel.id);
      if (!panel.contains(event.relatedTarget) && !trigger.includes(event.relatedTarget)) closePanels();
    });
  });

  // 電腦：滑到有面板的項目就展開（像 apple.com），移開稍等一下才收，避免滑過去時閃一下
  document.querySelectorAll(".mainnav__item").forEach((item) => {
    const toggle = item.querySelector("[data-mega-toggle]");
    const stay = () => clearTimeout(hoverTimer);
    const leave = () => {
      clearTimeout(hoverTimer);
      hoverTimer = setTimeout(() => { const p = openPanel(); if (p && p.dataset.hover) closePanels(); }, 220);
    };
    if (!toggle) {
      // 沒有面板的項目：滑過去時把滑鼠開的面板收起來
      item.addEventListener("mouseenter", () => { const p = openPanel(); if (hoverable.matches && p && p.dataset.hover) { stay(); hoverTimer = setTimeout(() => closePanels(), 120); } });
      return;
    }
    const panel = document.getElementById(toggle.getAttribute("aria-controls"));
    item.addEventListener("mouseenter", () => {
      if (!hoverable.matches) return;
      stay();
      if (panel.hidden) hoverTimer = setTimeout(() => open(panel, true), 90);
    });
    item.addEventListener("mouseleave", leave);
    panel.addEventListener("mouseenter", () => { if (hoverable.matches) stay(); });
    panel.addEventListener("mouseleave", () => { if (hoverable.matches) leave(); });
  });

  if (scrim) scrim.addEventListener("click", () => closePanels());
  document.addEventListener("click", (event) => {
    if (phone.matches || !openPanel()) return;
    if (event.target.closest("[data-mega-panel], [data-mega-toggle]")) return;
    closePanels();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (openPanel()) { event.preventDefault(); closeAll(true); return; }
    if (mmenu && !mmenu.hidden) { setMobileMenu(false); if (mnavToggle) mnavToggle.focus(); }
  });

  if (mnavToggle) mnavToggle.addEventListener("click", () => setMobileMenu(mmenu.hidden));
  if (mmenu) mmenu.addEventListener("click", (event) => { if (event.target.closest("a")) setMobileMenu(false); });
  const onViewport = () => { closePanels(); if (mmenu && !phone.matches && !mmenu.hidden) setMobileMenu(false); syncScrim(); };
  (phone.addEventListener ? phone.addEventListener("change", onViewport) : phone.addListener(onViewport));
})();

// 頁內區域導覽列：「目前頁名 ▾」展開完整清單；Esc、點外面、點連結都會收起來
(() => {
  document.querySelectorAll("[data-localnav]").forEach((nav) => {
    const toggle = nav.querySelector("[data-localnav-toggle]");
    const list = document.getElementById(toggle ? toggle.getAttribute("aria-controls") : "");
    if (!toggle || !list) return;
    const set = (on) => { list.hidden = !on; toggle.setAttribute("aria-expanded", String(on)); };
    toggle.addEventListener("click", () => set(list.hidden));
    nav.addEventListener("keydown", (event) => { if (event.key === "Escape" && !list.hidden) { set(false); toggle.focus(); } });
    document.addEventListener("click", (event) => { if (!list.hidden && !nav.contains(event.target)) set(false); });
    nav.addEventListener("focusout", (event) => { if (!list.hidden && event.relatedTarget && !nav.contains(event.relatedTarget)) set(false); });
  });
})();
