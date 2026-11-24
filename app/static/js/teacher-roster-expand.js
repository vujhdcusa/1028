/**
 * 導師名單：原頁展開摘要、件數按鈕篩選，並記住篩選、展開與捲動位置。
 * 點「打開完整資料」離開後按瀏覽器上一頁回來，仍停在原來的位置。
 * 狀態只存在這個瀏覽器分頁（sessionStorage），只有學生編號與篩選字，不含學生資料內容。
 */
(function () {
  var KEY = "teacherRosterState:" + location.pathname;

  function load() {
    try { return JSON.parse(sessionStorage.getItem(KEY) || "{}"); } catch (e) { return {}; }
  }
  function save(state) {
    try { sessionStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* 無痕模式等：不記住也能用 */ }
  }

  function init() {
    var table = document.getElementById("teacher-roster-table");
    if (!table) return;
    var state = load();
    var buttons = document.querySelectorAll("[data-status-filter]");
    var search = document.getElementById("roster-search");

    function setStatus(key) {
      window.rosterStatusFilter = key || "";
      buttons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-status-filter") === key)); });
      if (window.rosterApplyFilter) window.rosterApplyFilter();
      state.status = key || "";
      save(state);
    }
    function setExpanded(id, open) {
      var detail = document.getElementById("student-expand-" + id);
      var toggle = document.querySelector("#student-row-" + id + " [data-row-expand-toggle]");
      if (!detail || !toggle) return;
      detail.hidden = !open;
      toggle.setAttribute("aria-expanded", String(open));
      toggle.textContent = open ? "收合" : "展開";
      state.open = (state.open || []).filter(function (x) { return x !== id; });
      if (open) state.open.push(id);
      save(state);
    }

    buttons.forEach(function (b) {
      b.addEventListener("click", function () {
        var key = b.getAttribute("data-status-filter");
        setStatus(window.rosterStatusFilter === key ? "" : key);
      });
    });
    table.addEventListener("click", function (event) {
      var toggle = event.target.closest("[data-row-expand-toggle]");
      if (!toggle) return;
      var row = toggle.closest("tr");
      setExpanded(row.getAttribute("data-student-id"), toggle.getAttribute("aria-expanded") !== "true");
    });
    if (search) search.addEventListener("input", function () { state.q = search.value; save(state); });

    // 還原：網址有 ?status= 以網址為準（從首頁件數點進來），否則用上次的
    var fromUrl = (location.search.match(/[?&]status=(pending|returned|confirmed)/) || [])[1];
    if (search && state.q && !search.value) { search.value = state.q; }
    setStatus(fromUrl || state.status || "");
    (state.open || []).slice().forEach(function (id) { setExpanded(id, true); });
    if (state.scroll) window.scrollTo(0, state.scroll);

    var ticking = false;
    window.addEventListener("scroll", function () {
      if (ticking) return;
      ticking = true;
      window.requestAnimationFrame(function () { state.scroll = window.scrollY; save(state); ticking = false; });
    }, { passive: true });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
