/* 頂端搜尋框：邊打字邊出結果（2026-11-29 使用者：搜尋有沒有更好的呈現方式）
   - 打字後 0.18 秒向 /student/search?format=json 查，結果在搜尋框下方依類型分組，打到的字標亮
   - 上下鍵選、Enter 打開選中的；沒選就照舊送出到完整的搜尋頁；Esc 收起 */
(function () {
  "use strict";
  var form = document.querySelector("form.topbar__search");
  var input = form && form.querySelector('input[name="q"]');
  if (!input || !window.fetch) return;
  var ORDER = ["功能", "成績", "證照", "經歷"];
  var ICONS = {
    "功能": '<path d="M4 6h16M4 12h16M4 18h10"/>',
    "成績": '<path d="M7 3.5h7l4 4V20H7z"/><path d="M9.5 13h5M9.5 16.5h5"/>',
    "證照": '<circle cx="12" cy="9" r="5"/><path d="m9 13.5-1.5 7L12 18l4.5 2.5-1.5-7"/>',
    "經歷": '<path d="M4 20V10l8-6 8 6v10z"/><path d="M10 20v-6h4v6"/>'
  };
  var pop = document.createElement("div");
  pop.className = "tsearch"; pop.id = "tsearch-pop"; pop.hidden = true;
  pop.setAttribute("role", "listbox"); pop.setAttribute("aria-label", "搜尋結果");
  form.appendChild(pop);
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-controls", "tsearch-pop");
  input.setAttribute("aria-expanded", "false");
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("autocomplete", "off");

  var timer = 0, ctrl = null, active = -1, options = [];
  function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function mark(text, q) {
    var t = esc(text), k = esc(q);
    if (!k) return t;
    var i = t.toLowerCase().indexOf(k.toLowerCase());
    return i < 0 ? t : t.slice(0, i) + "<mark>" + t.slice(i, i + k.length) + "</mark>" + t.slice(i + k.length);
  }
  function show(open) {
    pop.hidden = !open;
    input.setAttribute("aria-expanded", String(open));
    if (!open) { active = -1; input.removeAttribute("aria-activedescendant"); }
  }
  function setActive(i) {
    options.forEach(function (o) { o.classList.remove("is-active"); o.setAttribute("aria-selected", "false"); });
    active = i;
    if (i >= 0 && options[i]) {
      options[i].classList.add("is-active"); options[i].setAttribute("aria-selected", "true");
      input.setAttribute("aria-activedescendant", options[i].id);
      options[i].scrollIntoView({ block: "nearest" });
    } else input.removeAttribute("aria-activedescendant");
  }
  function render(q, results) {
    var groups = {};
    results.forEach(function (r) { (groups[r[0]] = groups[r[0]] || []).push(r); });
    var html = "", n = 0;
    ORDER.forEach(function (kind) {
      var list = groups[kind];
      if (!list) return;
      html += '<p class="tsearch__group"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + ICONS[kind] + "</svg>" + kind + "</p>";
      list.slice(0, 6).forEach(function (r) {
        html += '<a class="tsearch__item" role="option" id="tsearch-o' + n + '" aria-selected="false" href="' + esc(r[2]) + '">' + mark(r[1], q) + "</a>";
        n++;
      });
    });
    var all = form.getAttribute("action") + "?q=" + encodeURIComponent(q);
    if (!n) html = '<p class="tsearch__empty">找不到「' + esc(q) + '」，換個說法試試。</p>';
    html += '<a class="tsearch__all" href="' + esc(all) + '">看全部結果' + (results.length ? "（" + results.length + " 筆）" : "") + " →</a>";
    pop.innerHTML = html;
    options = Array.prototype.slice.call(pop.querySelectorAll(".tsearch__item"));
    setActive(-1);
    show(true);
  }
  function query() {
    var q = input.value.trim();
    if (!q) { show(false); return; }
    if (ctrl) ctrl.abort();
    ctrl = window.AbortController ? new AbortController() : null;
    fetch(form.getAttribute("action") + "?format=json&q=" + encodeURIComponent(q), { credentials: "same-origin", signal: ctrl ? ctrl.signal : undefined })
      .then(function (r) { return r.ok ? r.json() : { results: [] }; })
      .then(function (data) { if (input.value.trim() === q) render(q, data.results || []); })
      .catch(function () { /* 被新的輸入取消，或網路問題：維持原樣 */ });
  }
  input.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(query, 180); });
  input.addEventListener("focus", function () { if (input.value.trim() && pop.innerHTML) show(true); });
  input.addEventListener("keydown", function (event) {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      if (pop.hidden) { if (input.value.trim()) query(); return; }
      event.preventDefault();
      var n = options.length;
      if (!n) return;
      setActive(event.key === "ArrowDown" ? (active + 1) % n : (active <= 0 ? n - 1 : active - 1));
    } else if (event.key === "Enter" && !pop.hidden && active >= 0 && options[active]) {
      event.preventDefault();
      window.location.href = options[active].href;
    } else if (event.key === "Escape" && !pop.hidden) {
      event.preventDefault(); event.stopPropagation(); show(false);
    }
  });
  document.addEventListener("click", function (event) { if (!form.contains(event.target)) show(false); });
})();
