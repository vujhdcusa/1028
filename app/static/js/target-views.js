(function () {
  const list = document.getElementById("target-list-panel");
  const map = document.getElementById("target-map-panel");
  const controls = document.querySelector("[data-target-view-switch]");
  const more = list.querySelector("[data-target-more]");
  const rows = [...list.querySelectorAll("[data-ranking-list] > li")];
  const pageSize = 12;
  let limit = pageSize;

  function display(view) {
    if (!controls) return;
    list.hidden = view === "map";
    map.hidden = !list.hidden;
    controls.querySelectorAll("[data-target-view]").forEach(button => {
      button.setAttribute("aria-pressed", String(button.dataset.targetView === view));
    });
  }

  function renderRows() {
    const matches = rows.filter(row => !row.hidden);
    rows.forEach(row => row.classList.remove("target-row-overflow"));
    matches.slice(limit).forEach(row => row.classList.add("target-row-overflow"));
    more.hidden = matches.length <= limit;
    return matches;
  }

  function reveal(id) {
    const detail = document.getElementById("target-program-" + id);
    if (!detail || !list.contains(detail)) return;
    const row = detail.closest("li");
    const index = rows.filter(item => !item.hidden || item === row).indexOf(row);
    limit = Math.max(limit, index + 1);
    renderRows();
    row.classList.remove("target-row-overflow");
    display("list");
    detail.open = true;
    return detail;
  }

  function restoreView() {
    const url = new URL(location.href);
    display(url.searchParams.get("view") === "map" ? "map" : "list");
    if (url.hash.startsWith("#target-program-")) {
      // 12-24 回報：加入志願序後畫面停在頁首，「已加入」寫在下面那張卡片裡看不到。
      // 整頁設了平滑捲動，瀏覽器自己的 # 跳轉常被載入中的版面變動打斷而停在頁首，所以這裡直接跳到那張卡片。
      const detail = reveal(url.hash.slice("#target-program-".length));
      if (detail) detail.scrollIntoView({block: "start", behavior: "instant"});
    } else if (url.hash === "#target-programs") {
      display("list");
    }
  }

  if (controls) {
    controls.hidden = false;
    controls.addEventListener("click", event => {
      const button = event.target.closest("[data-target-view]");
      if (!button || button.getAttribute("aria-pressed") === "true") return;
      const view = button.dataset.targetView;
      const url = new URL(location.href);
      if (view === "map") url.searchParams.set("view", "map");
      else url.searchParams.delete("view");
      url.hash = "";
      history.pushState(history.state, "", url);
      display(view);
    });
  }

  more.addEventListener("click", () => {
    const next = limit;
    limit += pageSize;
    const firstNew = renderRows()[next];
    if (firstNew) firstNew.querySelector("summary").focus();
  });
  document.addEventListener("target-filter:refresh", renderRows);
  // 11-29 新版「地圖找學校」是獨立一頁、不顯示清單：點「看準備度」直接換到二技／插大頁的那一列
  const explorer = list.closest("[data-target-mode]");
  const mapOnly = explorer && explorer.dataset.targetMode === "map";
  document.addEventListener("click", event => {
    const link = event.target.closest("[data-open-program], [data-sheet-goto], a[href='#target-programs']");
    if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const id = link.dataset.openProgram || link.dataset.sheetGoto;
    if (mapOnly) {
      event.preventDefault();
      event.stopPropagation();
      location.href = explorer.dataset.listUrl + (id ? "#target-program-" + id : "#target-programs");
      return;
    }
    if (id) {
      const url = new URL(location.href);
      url.searchParams.delete("view");
      url.hash = "target-program-" + id;
      history.pushState(history.state, "", url);
      reveal(id);
    } else {
      display("list");
    }
  }, true);
  document.querySelector("[data-target-filter]").addEventListener("submit", event => {
    const form = event.currentTarget;
    const view = document.createElement("input");
    view.type = "hidden";
    view.name = "view";
    view.value = list.hidden ? "map" : "list";
    form.append(view);
  }, { once: true });
  window.addEventListener("popstate", restoreView);
  window.addEventListener("hashchange", restoreView);
  window.addEventListener("pageshow", restoreView);
  renderRows();
  restoreView();
})();
