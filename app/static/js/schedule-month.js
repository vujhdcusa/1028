// 招生時程月曆：勾選分類後立刻套用篩選（沒有 JavaScript 時，按「套用」按鈕也能用）。
(function () {
  document.querySelectorAll("[data-print-calendar]").forEach(function (button) {
    button.addEventListener("click", function () { window.print(); });
  });
  var form = document.querySelector("[data-month-filter]");
  if (!form) return;
  form.addEventListener("change", function (event) {
    if (event.target && event.target.name === "show") form.submit();
  });
})();
