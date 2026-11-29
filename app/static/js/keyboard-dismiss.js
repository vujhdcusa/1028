/* 手指點空白處收起鍵盤（2026-11-30 手感巡檢）：iPhone、iPad 的 Safari 不會自己收，安卓本來就會。
   只處理手指（滑鼠、觸控筆照瀏覽器原本行為）；捲動、拖曳、長按選字、兩指縮放都不收。 */
(function () {
  "use strict";
  // 點到這些不收：輸入框本身、按得動的東西、會跟輸入框一起用的 label 與選單
  var KEEP = "input, textarea, select, option, button, a[href], label, summary, [contenteditable]:not([contenteditable='false'])," +
    " [role='button'], [role='link'], [role='option'], [role='listbox'], [role='menu'], [role='menuitem'], [role='combobox']," +
    " [role='tab'], [role='switch'], [role='checkbox'], [role='radio'], [role='slider'], [tabindex]:not([tabindex='-1']), [draggable='true']";
  var start = null;

  function typing() {
    var el = document.activeElement;
    if (!el) return null;
    if (el.isContentEditable || el.tagName === "TEXTAREA") return el;
    if (el.tagName !== "INPUT" || /^(checkbox|radio|button|submit|reset|file|image|range|color)$/.test(el.type)) return null;
    return el;
  }

  document.addEventListener("pointerdown", function (event) {
    start = event.pointerType === "touch" && event.isPrimary ? { x: event.clientX, y: event.clientY, t: Date.now() } : null;
  }, { capture: true, passive: true });

  // 瀏覽器接手捲動或縮放時會送 pointercancel
  document.addEventListener("pointercancel", function () { start = null; }, { capture: true, passive: true });

  document.addEventListener("pointerup", function (event) {
    var from = start;
    start = null;
    if (!from || event.pointerType !== "touch") return;
    if (Math.abs(event.clientX - from.x) > 10 || Math.abs(event.clientY - from.y) > 10 || Date.now() - from.t > 500) return;
    var field = typing();
    if (!field) return;
    var target = event.target;
    if (target && target.closest && target.closest(KEEP)) return;
    field.blur();
  }, { capture: true, passive: true });
})();
