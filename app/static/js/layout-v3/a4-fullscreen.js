/* 自傳／備審 A4 編輯區「全景」（2026-11-29 使用者：點進去直接全景檢視、要有退出；不然整頁一條捲軸、紙張區又一條，太擠）
   - 工具列多一顆「全景」：按下去整個編輯區鋪滿畫面，整頁不捲動，只剩紙張區一條捲軸
   - 同一顆變「退出」，Esc 也能退出；電腦、平板、手機都一樣（工具列高度用量的，換行也不會蓋到紙） */
(function () {
  "use strict";
  var root = document.documentElement;
  document.querySelectorAll(".bio-paper-workspace").forEach(function (ws) {
    var bar = ws.querySelector(".pv-inline-tools");
    if (!bar || ws.querySelector("[data-a4-full]")) return;
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "f5-icon a4-full-btn";
    btn.setAttribute("data-a4-full", "");
    btn.setAttribute("data-f5-collapse", "6");  // 12-01 走查：手機工具列太擠時收進「⋯ 更多」，讓「儲存」「送出」留在畫面上
    btn.setAttribute("aria-pressed", "false");
    var ICON_IN = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg>';
    var ICON_OUT = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" aria-hidden="true"><path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/></svg>';
    function label(on) {
      btn.innerHTML = (on ? ICON_OUT : ICON_IN) + '<span class="f5-label">' + (on ? "退出" : "全景") + "</span>";
      btn.setAttribute("aria-label", on ? "退出全景" : "全景檢視（鋪滿畫面）");
      btn.title = on ? "退出全景（Esc）" : "全景檢視";
      btn.setAttribute("aria-pressed", String(on));
    }
    label(false);
    var zoom = bar.querySelector(".bio-a4-zoom");
    bar.insertBefore(btn, zoom || bar.querySelector(".f5-spacer") || null);

    function fitBar() { ws.style.setProperty("--a4-bar", bar.offsetHeight + "px"); }
    var on = false;
    function set(value) {
      on = value;
      root.classList.toggle("a4-full", on);
      ws.classList.toggle("is-a4-full", on);
      label(on);
      fitBar();
      window.dispatchEvent(new Event("resize"));  // 讓「整頁」縮放依新的大小重算
      btn.focus({ preventScroll: true });
    }
    btn.addEventListener("click", function () { set(!on); });
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape" || !on) return;
      if (document.querySelector("dialog[open], .f5-send__dialog:not([hidden])")) return;  // 先關掉開著的小視窗
      set(false);
    });
    window.addEventListener("resize", function () { if (on) fitBar(); });
  });
})();
