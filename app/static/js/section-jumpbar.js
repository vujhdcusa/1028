/* 12-02 使用者：「點左邊的選單就直接到主要的地方，不要一直往下捲」。
   長頁面頂端黏一列區塊切換鈕（<nav data-section-jumpbar>，裡面是一般的 <a href="#區塊id">，沒有 JavaScript 也能跳）。
   這支程式只做兩件事：點了立刻跳（不慢慢捲）；捲到哪一區，那一顆就亮。樣式在 css/section-jumpbar.css。 */
(function () {
  "use strict";
  document.querySelectorAll("[data-section-jumpbar]").forEach(function (bar) {
    // 這次頁面上沒有的區塊（例如還沒有學分資料就沒有進度圖）：那一顆拿掉，不留按了沒反應的按鈕
    var links = Array.prototype.slice.call(bar.querySelectorAll('a[href^="#"]')).filter(function (link) {
      if (document.getElementById(link.getAttribute("href").slice(1))) return true;
      link.remove();
      return false;
    });
    // 12-28 測試報告 F039：手機放不下時右邊淡出，看得出還有按鈕、可以往左滑
    function more() { bar.classList.toggle("has-more", bar.scrollWidth - bar.clientWidth - bar.scrollLeft > 4); }
    bar.addEventListener("scroll", more, {passive: true});
    window.addEventListener("resize", more);
    window.addEventListener("load", more);
    more();
    var targets = links.map(function (link) { return document.getElementById(link.getAttribute("href").slice(1)); });
    // 12-14 地圖找學校：data-jump-hide-hidden＝目標這時候看不到（被地區按鈕篩掉）就把那一顆收起來，篩回來再出現
    var hideHidden = bar.hasAttribute("data-jump-hide-hidden");
    function shown(target) { return !!target && target.getClientRects().length > 0; }
    // data-jump-first="選擇器"：目標改成符合選擇器、目前看得到的第一個（同一區的第一所被篩掉時，跳到下一所）
    function live(i) {
      var selector = links[i].getAttribute("data-jump-first");
      if (!selector) return targets[i];
      var all = document.querySelectorAll(selector);
      for (var k = 0; k < all.length; k++) if (shown(all[k])) return all[k];
      return targets[i];
    }
    function mark(index) {
      links.forEach(function (link, i) {
        if (i === index) link.setAttribute("aria-current", "true"); else link.removeAttribute("aria-current");
      });
    }
    links.forEach(function (link, i) {
      link.addEventListener("click", function (event) {
        var target = live(i);
        if (!target) return;
        event.preventDefault();
        target.scrollIntoView({block: "start", behavior: "instant"});
        history.replaceState(null, "", link.getAttribute("href"));
        mark(i);
        pinned = i;
      });
    });
    // 目前這一區：標題已經捲到切換鈕下方的最後一個；捲到底就是最後一個
    var pinned = -1, ticking = false;
    function measure() {
      ticking = false;
      var line = bar.getBoundingClientRect().bottom + 40, best = 0;
      if (hideHidden) links.forEach(function (link, i) { link.hidden = !shown(live(i)); });
      links.forEach(function (link, i) { var target = live(i); if (shown(target) && target.getBoundingClientRect().top <= line) best = i; });
      if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4) {
        best = targets.length - 1;
        while (hideHidden && best > 0 && !shown(live(best))) best--;  // 最後一顆被收起來時，亮看得到的最後一顆
      }
      // 剛點的那一顆：兩區並排（例如左邊細項、右邊下一步）時，不要被捲動判斷改掉
      if (pinned >= 0) { best = pinned; pinned = -1; }
      mark(best);
    }
    window.addEventListener("scroll", function () { if (!ticking) { ticking = true; window.setTimeout(measure, 80); } }, {passive: true});
    if (hideHidden) document.addEventListener("click", function () { window.setTimeout(measure, 120); });
    // 手機「一次先顯示 10 所」和篩選比這支程式晚執行：整頁載入完再算一次，不然點不到的地區會先留在列上
    if (hideHidden) window.addEventListener("load", function () { window.setTimeout(measure, 120); });
    measure();
  });
})();
