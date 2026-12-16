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

  function scroller(el) {
    // 真的在捲的那一層：實習履歷全頁編輯、對話框是裡面那層在捲，捲整個網頁沒有用（12-16 實測）
    for (var n = el.parentElement; n && n !== document.body; n = n.parentElement) {
      if (/auto|scroll/.test(getComputedStyle(n).overflowY) && n.scrollHeight > n.clientHeight + 4) return n;
    }
    return null;
  }

  function caretRect(el) {
    // 長文框比剩下的畫面還高：要看得到的是正在打的那一行，不是整個框
    var rect = el.getBoundingClientRect();
    if (el.tagName !== "TEXTAREA" || rect.height < 120) return rect;
    var style = getComputedStyle(el), copy = document.createElement("div"), mark = document.createElement("span");
    ["fontFamily", "fontSize", "fontWeight", "lineHeight", "letterSpacing", "paddingTop", "paddingRight", "paddingLeft",
      "borderTopWidth", "borderRightWidth", "borderLeftWidth", "borderStyle", "lineBreak"].forEach(function (key) { copy.style[key] = style[key]; });
    copy.style.cssText += ";position:fixed;top:0;left:0;visibility:hidden;box-sizing:border-box;white-space:pre-wrap;overflow-wrap:break-word;width:" + el.offsetWidth + "px";
    copy.textContent = el.value.slice(0, el.selectionEnd);
    mark.textContent = "\u200b";
    copy.appendChild(mark);
    document.body.appendChild(copy);
    var scale = el.offsetWidth ? rect.width / el.offsetWidth : 1;
    var top = rect.top + (mark.offsetTop - el.scrollTop) * scale;
    var height = mark.offsetHeight * scale;
    copy.remove();
    return { top: top, bottom: top + height, left: rect.left, width: rect.width };
  }

  function coveredTop(el, x, from) {
    // 上方固定或黏住的列（頂端列、儲存列）蓋到哪裡
    var y = from;
    for (var i = 0; i < 4; i++) {
      var hit = document.elementFromPoint(x, y + 2), bar = null;
      for (var n = hit; n && n !== document.body; n = n.parentElement) {
        if (/fixed|sticky/.test(getComputedStyle(n).position)) { bar = n; break; }
      }
      if (!bar || bar.contains(el) || bar.getBoundingClientRect().bottom <= y) break;
      y = bar.getBoundingClientRect().bottom;
    }
    return y;
  }

  var padded = null;
  function keepVisible(el) {
    // 鍵盤升起後再確認一次：正在打的地方要在鍵盤上面、也不能躲在上方固定列後面
    var view = window.visualViewport;
    var top = view ? view.offsetTop : 0;
    var bottom = top + (view ? view.height : window.innerHeight);
    var box = scroller(el);
    function hidden() {
      var rect = caretRect(el);
      var x = Math.min(Math.max(rect.left + rect.width / 2, 4), window.innerWidth - 4);
      if (rect.bottom > bottom - 8) return rect.bottom - bottom + 16;
      var cover = coveredTop(el, x, top);
      return rect.top < cover + 4 ? rect.top - cover - 12 : 0;
    }
    function move() { var by = hidden(); if (by) (box || window).scrollBy({ top: by, behavior: "instant" }); }
    move();
    if (hidden() > 0 && !padded) {      // 已經捲到底還是被鍵盤擋住：先墊高，離開欄位就拿掉
      padded = { el: box || document.body, value: (box || document.body).style.paddingBottom };
      padded.el.style.paddingBottom = Math.max(window.innerHeight - bottom, 0) + 80 + "px";
      move();
    }
  }

  var timer = 0;
  function check(wait) {
    clearTimeout(timer);
    timer = setTimeout(function () {
      if (root.hasAttribute("data-kb-open") && isTyping(document.activeElement)) keepVisible(document.activeElement);
    }, wait);
  }

  document.addEventListener("focusin", function (event) {
    if (narrow && !narrow.matches) return;
    if (!isTyping(event.target)) return;
    root.setAttribute("data-kb-open", "");
    check(350);
  });
  document.addEventListener("focusout", function () {
    // 從一格跳到下一格時不要閃一下：等焦點落定再判斷
    setTimeout(function () {
      if (isTyping(document.activeElement)) return;
      root.removeAttribute("data-kb-open");
      if (padded) { padded.el.style.paddingBottom = padded.value; padded = null; }
    }, 120);
  });
  // 鍵盤比較慢才升起、換成注音選字列變高、打字打到下一行
  if (window.visualViewport) window.visualViewport.addEventListener("resize", function () { check(80); });
  document.addEventListener("input", function () { check(80); });
})();
