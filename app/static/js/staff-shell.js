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
    const label = sideButton.querySelector(".topbar__side-text");
    if (label) label.textContent = right ? "選單靠左" : "選單靠右";
    sideButton.title = right ? "把選單換到左邊" : "把選單換到右邊";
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

  // 第一次畫面不播動畫，載入完成後才開
  requestAnimationFrame(() => requestAnimationFrame(() => root.classList.add("sb-ready")));
})();
