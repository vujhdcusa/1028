// 12-02 走查（清單第 15 項）：手機鍵盤打開時，底部固定列不能擋住輸入框。
// 輸入框、多行文字框、下拉選單取得焦點時，在 <html> 加 data-kb-open，CSS 讓底部列讓開；離開後拿掉。
(function () {
  var root = document.documentElement;
  var narrow = window.matchMedia ? window.matchMedia("(max-width: 720px)") : null;
  var SKIP = /^(checkbox|radio|button|submit|reset|file|image|range|color|hidden)$/i;

  function isTyping(el) {
    if (!el || el.disabled || el.readOnly) return false;
    if (el.isContentEditable) return true;
    var tag = el.tagName;
    if (tag === "TEXTAREA" || tag === "SELECT") return true;
    return tag === "INPUT" && !SKIP.test(el.type || "text");
  }

  function keepVisible(el) {
    // 鍵盤升起後再確認一次：欄位底部要在可視範圍內，被擋就往上捲
    var view = window.visualViewport;
    var bottom = view ? view.offsetTop + view.height : window.innerHeight;
    var rect = el.getBoundingClientRect();
    if (rect.bottom > bottom - 8) window.scrollBy(0, rect.bottom - bottom + 16);
  }

  document.addEventListener("focusin", function (event) {
    if (narrow && !narrow.matches) return;
    if (!isTyping(event.target)) return;
    root.setAttribute("data-kb-open", "");
    var el = event.target;
    setTimeout(function () { if (document.activeElement === el) keepVisible(el); }, 350);
  });
  document.addEventListener("focusout", function () {
    // 從一格跳到下一格時不要閃一下：等焦點落定再判斷
    setTimeout(function () {
      if (!isTyping(document.activeElement)) root.removeAttribute("data-kb-open");
    }, 120);
  });
})();
