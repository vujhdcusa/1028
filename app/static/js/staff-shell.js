// 教職員側欄（2026-11-24 第 6 項）：電腦版收合並記住、大類展開記住；手機版抽屜（Esc、點背景、點連結關閉）。
// 記憶只存在這台瀏覽器的 localStorage；讀寫失敗（無痕、被封鎖）時照常使用，只是不記住。
(() => {
  const root = document.documentElement;
  const sidebar = document.getElementById("staff-sidebar");
  if (!sidebar) return;
  const SIDEBAR_KEY = "staff-sidebar";
  const GROUPS_KEY = "staff-sidebar-groups";
  const read = (key) => { try { return localStorage.getItem(key); } catch (e) { return null; } };
  const write = (key, value) => { try { if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, value); } catch (e) { /* 不記住就算了 */ } };
  const isMobile = () => window.matchMedia("(max-width: 900px)").matches;

  // ---- 收合（電腦版） ----
  const collapseButton = sidebar.querySelector("[data-sidebar-collapse]");
  const syncCollapse = () => {
    const collapsed = root.getAttribute("data-sidebar") === "collapsed";
    if (collapseButton) {
      collapseButton.setAttribute("aria-pressed", String(collapsed));
      collapseButton.title = collapsed ? "展開側欄" : "收合側欄";
    }
  };
  if (collapseButton) {
    collapseButton.addEventListener("click", () => {
      const collapsed = root.getAttribute("data-sidebar") === "collapsed";
      if (collapsed) root.removeAttribute("data-sidebar"); else root.setAttribute("data-sidebar", "collapsed");
      write(SIDEBAR_KEY, collapsed ? null : "collapsed");
      syncCollapse();
    });
  }
  syncCollapse();

  // ---- 選單靠左／靠右（記住；手機抽屜也跟著換邊） ----
  const sideButton = document.querySelector("[data-side-toggle]");
  const syncSide = () => {
    const right = root.getAttribute("data-sidebar-side") === "right";
    if (!sideButton) return;
    sideButton.setAttribute("aria-pressed", String(right));
    const label = sideButton.querySelector(".side-toggle-label");
    if (label) label.textContent = right ? "選單位置：靠右（點一下換回左邊）" : "選單位置：靠左（點一下換到右邊）";
  };
  if (sideButton) {
    sideButton.addEventListener("click", () => {
      const right = root.getAttribute("data-sidebar-side") === "right";
      if (right) root.removeAttribute("data-sidebar-side"); else root.setAttribute("data-sidebar-side", "right");
      write("staff-sidebar-side", right ? null : "right");
      syncSide();
    });
  }
  syncSide();

  // ---- 大類展開／收起（記住；有目前頁面的大類一律展開） ----
  let saved = {};
  try { saved = JSON.parse(read(GROUPS_KEY) || "{}") || {}; } catch (e) { saved = {}; }
  sidebar.querySelectorAll(".sidebar__group").forEach((group) => {
    const title = group.querySelector(".sidebar__group-title");
    if (!title) return;
    const name = group.getAttribute("data-sidebar-group");
    const hasCurrent = !!group.querySelector('[aria-current="page"]');
    const open = hasCurrent || saved[name] !== false;
    title.setAttribute("aria-expanded", String(open));
    title.addEventListener("click", () => {
      const next = title.getAttribute("aria-expanded") !== "true";
      title.setAttribute("aria-expanded", String(next));
      saved[name] = next;
      write(GROUPS_KEY, JSON.stringify(saved));
    });
  });

  // ---- 手機抽屜 ----
  const opener = document.querySelector("[data-sidebar-open]");
  const scrim = document.querySelector("[data-sidebar-scrim]");
  const setDrawer = (open) => {
    if (open) root.setAttribute("data-sidebar-open", ""); else root.removeAttribute("data-sidebar-open");
    if (opener) opener.setAttribute("aria-expanded", String(open));
    if (scrim) scrim.hidden = !open;
    if (open) { const first = sidebar.querySelector('[aria-current="page"], .sidebar__link'); if (first) first.focus({ preventScroll: true }); }
  };
  if (opener) opener.addEventListener("click", () => setDrawer(!root.hasAttribute("data-sidebar-open")));
  if (scrim) scrim.addEventListener("click", () => setDrawer(false));
  sidebar.querySelectorAll("[data-sidebar-close]").forEach((button) => button.addEventListener("click", () => { setDrawer(false); if (opener) opener.focus(); }));
  sidebar.addEventListener("click", (event) => { if (isMobile() && event.target.closest("a")) setDrawer(false); });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && root.hasAttribute("data-sidebar-open")) { setDrawer(false); if (opener) opener.focus(); }
  });
  window.matchMedia("(max-width: 900px)").addEventListener("change", (event) => { if (!event.matches) setDrawer(false); });

  // ---- 拖拉調整側欄寬度（電腦版；收合與手機抽屜時分隔線不顯示） ----
  // 寬度存在 localStorage（read／write 已包 try/catch，讀不到就用預設寬度）；連點兩下恢復預設。
  const WIDTH_KEY = "staff-sidebar-width";
  const MIN_W = 208;
  const MAX_W = 480;
  const MIN_CONTENT = 520; // 內容區至少留這麼寬
  const resizer = document.querySelector("[data-sidebar-resizer]");
  if (resizer) {
    const maxAllowed = () => Math.max(MIN_W, Math.min(MAX_W, window.innerWidth - MIN_CONTENT));
    const clamp = (w) => Math.round(Math.min(maxAllowed(), Math.max(MIN_W, w)));
    const syncValue = () => {
      resizer.setAttribute("aria-valuemax", String(maxAllowed()));
      resizer.setAttribute("aria-valuenow", String(Math.round(sidebar.getBoundingClientRect().width)));
    };
    const apply = (w) => {
      root.style.setProperty("--sb-w-user", w + "px");
      root.setAttribute("data-sb-resized", "");
      syncValue();
    };
    const reset = () => {
      root.style.removeProperty("--sb-w-user");
      root.removeAttribute("data-sb-resized");
      write(WIDTH_KEY, null);
      syncValue();
    };
    const isRight = () => root.getAttribute("data-sidebar-side") === "right";
    const stored = parseInt(read(WIDTH_KEY), 10);
    if (stored >= MIN_W && stored <= MAX_W) apply(clamp(stored)); else reset();

    let dragging = false;
    resizer.addEventListener("pointerdown", (event) => {
      if (event.button !== undefined && event.button !== 0) return;
      dragging = true;
      root.classList.add("sb-resizing");
      try { resizer.setPointerCapture(event.pointerId); } catch (e) { /* 不支援就靠 pointermove 的 document 監聽 */ }
      event.preventDefault();
    });
    resizer.addEventListener("pointermove", (event) => {
      if (!dragging) return;
      const gap = parseFloat(getComputedStyle(root).getPropertyValue("--sb-gap")) || 12;
      const edge = isRight() ? window.innerWidth - event.clientX : event.clientX;
      apply(clamp(edge - gap));
    });
    const stop = () => {
      if (!dragging) return;
      dragging = false;
      root.classList.remove("sb-resizing");
      write(WIDTH_KEY, String(clamp(sidebar.getBoundingClientRect().width)));
      syncValue();
    };
    resizer.addEventListener("pointerup", stop);
    resizer.addEventListener("pointercancel", stop);
    resizer.addEventListener("dblclick", reset);
    resizer.addEventListener("keydown", (event) => {
      const step = event.shiftKey ? 48 : 16;
      const current = Math.round(sidebar.getBoundingClientRect().width);
      let next = null;
      if (event.key === "ArrowRight") next = current + (isRight() ? -step : step);
      else if (event.key === "ArrowLeft") next = current + (isRight() ? step : -step);
      else if (event.key === "Home") next = MIN_W;
      else if (event.key === "End") next = maxAllowed();
      else if (event.key === "Enter") { reset(); event.preventDefault(); return; }
      if (next === null) return;
      event.preventDefault();
      next = clamp(next);
      apply(next);
      write(WIDTH_KEY, String(next));
    });
    window.addEventListener("resize", () => {
      if (root.hasAttribute("data-sb-resized")) { const w = parseInt(root.style.getPropertyValue("--sb-w-user"), 10); if (w) apply(clamp(w)); }
      syncValue();
    });
    syncValue();
  }

  // ---- 換頁後側欄停在原本捲到的位置（11-28 使用者） ----
  // 離開前記下捲動位置（只存在這次瀏覽）；分組收合狀態還原後再對一次。
  // 如果目前這一項不在看得到的範圍（例如從搜尋或泡泡進來），才把它捲進來。
  const scroller = sidebar.querySelector(".sidebar__scroll");
  if (scroller) {
    const SCROLL_KEY = "staff-sidebar-scroll";
    const save = () => { try { sessionStorage.setItem(SCROLL_KEY, String(Math.round(scroller.scrollTop))); } catch (e) { /* 不記住就算了 */ } };
    const restore = () => {
      let saved = null;
      try { saved = sessionStorage.getItem(SCROLL_KEY); } catch (e) { /* 略過 */ }
      if (saved !== null) scroller.scrollTop = Number(saved) || 0;
      const current = scroller.querySelector('[aria-current="page"]');
      if (current) {
        const box = scroller.getBoundingClientRect(), r = current.getBoundingClientRect();
        // 11-29：只有整項完全看不到才捲（點到被底邊切一半的項目時，換頁後不要跳）
        if (r.bottom <= box.top || r.top >= box.bottom) scroller.scrollTop += r.top - box.top - box.height / 3;
      }
    };
    restore();
    sidebar.addEventListener("click", (event) => { if (event.target.closest && event.target.closest("a[href]")) save(); });
    scroller.addEventListener("scroll", () => { clearTimeout(scroller._t); scroller._t = setTimeout(save, 120); }, { passive: true });
    window.addEventListener("pagehide", save);
  }

  // 專心模式（導師看自傳、履歷）：按「顯示選單列」把收起來的頂端列叫出來，再按一次收回去
  const focusMenu = document.querySelector("[data-focus-menu]");
  if (focusMenu) {
    focusMenu.addEventListener("click", () => {
      const show = !root.hasAttribute("data-focus-menu");
      root.toggleAttribute("data-focus-menu", show);
      focusMenu.setAttribute("aria-pressed", show ? "true" : "false");
      focusMenu.textContent = show ? "收起選單列" : "顯示選單列";
    });
  }

  // 第一次畫面不播動畫，載入完成後才開
  requestAnimationFrame(() => requestAnimationFrame(() => root.classList.add("sb-ready")));
})();
