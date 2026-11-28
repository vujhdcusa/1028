/* 鈴鐺通知小視窗（2026-11-29 使用者：通知頁不好看，改成從鈴鐺彈出、有箭頭指著鈴鐺的小視窗，類似 YouTube）
   - 按鈴鐺：在鈴鐺下方打開小視窗，內容向 /notifications/panel 抓（點了才抓）
   - 點視窗外、按 Esc、再按一次鈴鐺：關閉；Ctrl／Shift 點或沒有程式時，照舊打開完整的通知頁 */
(function () {
  "use strict";
  var bell = document.querySelector("[data-notif-bell]");
  if (!bell || !window.fetch) return;
  var pop = null, arrowLeft = 0, loading = false;

  function build() {
    pop = document.createElement("div");
    pop.className = "notif-pop";
    pop.id = "notif-pop";
    pop.setAttribute("role", "dialog");
    pop.setAttribute("aria-labelledby", "notif-pop-title");
    pop.hidden = true;
    pop.innerHTML = '<span class="notif-pop__arrow" aria-hidden="true"></span><div class="notif-pop__inner" data-notif-inner><p class="notif-pop__empty">載入中…</p></div>';
    document.body.appendChild(pop);
    bell.setAttribute("aria-controls", "notif-pop");
  }
  function place() {
    var r = bell.getBoundingClientRect();
    var w = Math.min(380, window.innerWidth - 16);
    var left = Math.max(8, Math.min(window.innerWidth - w - 8, r.right - w + 12));
    pop.style.width = w + "px";
    pop.style.left = left + "px";
    pop.style.top = (r.bottom + 10) + "px";
    arrowLeft = r.left + r.width / 2 - left;
    pop.style.setProperty("--arrow-x", arrowLeft + "px");
  }
  function open() {
    if (!pop) build();
    place();
    pop.hidden = false;
    bell.setAttribute("aria-expanded", "true");
    if (loading) return;
    loading = true;
    fetch(bell.getAttribute("data-panel-url"), { credentials: "same-origin", headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); })
      .then(function (html) { pop.querySelector("[data-notif-inner]").innerHTML = html; })
      .catch(function () {
        pop.querySelector("[data-notif-inner]").innerHTML = '<p class="notif-pop__empty">通知讀不到，<a href="' + bell.href + '">打開通知頁</a>。</p>';
      })
      .then(function () { loading = false; });
  }
  function close(focusBell) {
    if (!pop || pop.hidden) return;
    pop.hidden = true;
    bell.setAttribute("aria-expanded", "false");
    if (focusBell) bell.focus();
  }
  bell.addEventListener("click", function (event) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (pop && !pop.hidden) close(false); else open();
  });
  document.addEventListener("click", function (event) {
    if (!pop || pop.hidden) return;
    if (pop.contains(event.target) || bell.contains(event.target)) return;
    close(false);
  });
  document.addEventListener("keydown", function (event) { if (event.key === "Escape") close(true); });
  window.addEventListener("resize", function () { if (pop && !pop.hidden) place(); });
  window.addEventListener("scroll", function () { if (pop && !pop.hidden) place(); }, { passive: true });
})();
