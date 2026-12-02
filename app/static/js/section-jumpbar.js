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
    var targets = links.map(function (link) { return document.getElementById(link.getAttribute("href").slice(1)); });
    function mark(index) {
      links.forEach(function (link, i) {
        if (i === index) link.setAttribute("aria-current", "true"); else link.removeAttribute("aria-current");
      });
    }
    links.forEach(function (link, i) {
      link.addEventListener("click", function (event) {
        if (!targets[i]) return;
        event.preventDefault();
        targets[i].scrollIntoView({block: "start", behavior: "instant"});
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
      targets.forEach(function (target, i) { if (target && target.getBoundingClientRect().top <= line) best = i; });
      if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4) best = targets.length - 1;
      // 剛點的那一顆：兩區並排（例如左邊細項、右邊下一步）時，不要被捲動判斷改掉
      if (pinned >= 0) { best = pinned; pinned = -1; }
      mark(best);
    }
    window.addEventListener("scroll", function () { if (!ticking) { ticking = true; window.setTimeout(measure, 80); } }, {passive: true});
    measure();
  });
})();
