/* 12-02 使用者：「改實習履歷頁」——整份履歷約 8,400 像素高（封面、履歷表、自傳、成績單、證照、競賽、缺曠紀錄上下疊），
   報告當天要一直往下捲。紙的上方加一列黏在頂端的切換鈕（樣式同證照上傳的「單張｜一次多張」）：
   點一下跳到那一頁；捲到哪一頁，那一顆就亮起來。只在電腦版（≥1100px）顯示，手機原本的分步版面不變。 */
(function () {
  "use strict";
  var bar = document.querySelector("[data-rz-jumpbar]");
  var paper = bar && bar.closest("[data-paper]");
  if (!paper) return;
  var pages = Array.prototype.slice.call(paper.querySelectorAll(".rz-page[data-focus-page]"));
  if (pages.length < 2) return;

  function label(page) {
    var head = page.querySelector(".rz-head--title, h2");
    var text = page.getAttribute("aria-label") || (head && head.textContent) || "";
    return text.replace(/\s+/g, "").replace("實習生履歷表", "履歷表").replace("缺曠記錄", "缺曠紀錄");
  }

  var buttons = pages.map(function (page, index) {
    var button = document.createElement("button");
    button.type = "button";
    button.textContent = label(page) || ("第 " + (index + 1) + " 頁");
    button.setAttribute("aria-current", "false");
    button.addEventListener("click", function () {
      page.scrollIntoView({block: "start", behavior: "instant"});
      mark(index);
    });
    bar.appendChild(button);
    return button;
  });
  bar.hidden = false;

  var current = -1;
  function mark(index) {
    if (index === current) return;
    current = index;
    buttons.forEach(function (button, i) { button.setAttribute("aria-current", i === index ? "true" : "false"); });
  }
  // 露出最多的那一頁就是目前這一頁（和右邊「我的資料」切換卡片的算法一樣）
  var ticking = false;
  function measure() {
    ticking = false;
    var viewport = window.innerHeight, best = 0, bestVisible = -1;
    pages.forEach(function (page, index) {
      var rect = page.getBoundingClientRect();
      var visible = Math.max(0, Math.min(rect.bottom, viewport) - Math.max(rect.top, 0));
      if (visible > bestVisible) { bestVisible = visible; best = index; }
    });
    mark(best);
  }
  function schedule() { if (!ticking) { ticking = true; window.setTimeout(measure, 80); } }
  window.addEventListener("scroll", schedule, {passive: true});
  window.addEventListener("resize", schedule);
  measure();
})();
