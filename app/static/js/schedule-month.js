// 行事曆：勾選分類後立刻套用篩選（沒有 JavaScript 時，按「套用」按鈕也能用）；
// 「＋ 新增行程」直接展開下方表單；指到「接下來」的某一件時，月曆上那一天跟著亮起來。
(function () {
  document.querySelectorAll("[data-print-calendar]").forEach(function (button) {
    button.addEventListener("click", function () { window.print(); });
  });

  var add = document.getElementById("new-calendar-event");
  document.querySelectorAll("[data-open-add]").forEach(function (link) {
    link.addEventListener("click", function (event) {
      if (!add) return;
      event.preventDefault();
      add.open = true;
      add.scrollIntoView({ behavior: "smooth", block: "start" });
      var first = add.querySelector("input[name=title]");
      if (first) first.focus({ preventScroll: true });
    });
  });

  // 「接下來」與月曆連動：同一個月才有那一格，指到就標出來
  document.querySelectorAll("[data-jump]").forEach(function (item) {
    var cell = document.querySelector('.smonth__cell[data-day="' + item.getAttribute("data-jump") + '"]');
    if (!cell) return;
    function on() { cell.classList.add("is-hinted"); }
    function off() { cell.classList.remove("is-hinted"); }
    item.addEventListener("mouseenter", on);
    item.addEventListener("focus", on);
    item.addEventListener("mouseleave", off);
    item.addEventListener("blur", off);
  });

  // 「列印與同步」選單：選了其中一項就收起來
  document.querySelectorAll(".smonth__menu").forEach(function (menu) {
    menu.addEventListener("click", function (event) {
      if (event.target.closest(".smonth__menu-list a, .smonth__menu-list button")) menu.open = false;
    });
  });

  // 從「接下來」點進來：把那一天捲到畫面中間，看得到它亮一下和下面的詳情
  var picked = document.querySelector(".smonth__cell.is-selected");
  if (picked && location.hash === "#schedule-month") picked.scrollIntoView({ block: "center" });

  // 從選單跳到收起來的區塊時，自動展開
  function openTarget() {
    var target = location.hash && document.getElementById(location.hash.slice(1));
    var fold = target && target.querySelector("details[data-fold]");
    if (fold) fold.open = true;
  }
  window.addEventListener("hashchange", openTarget);
  openTarget();

  var form = document.querySelector("[data-month-filter]");
  if (!form) return;
  form.addEventListener("change", function (event) {
    if (event.target && event.target.name === "show") form.submit();
  });
})();
