// 點進度帶下方的狀態，只留下那一類校系；再點一次回到全部。沒有 JavaScript 時整份清單照常顯示。
(function () {
  var box = document.querySelector('[data-review-counts]');
  if (!box) return;
  var rows = document.querySelectorAll('.target-ranking__list > li[data-review-key]');
  box.addEventListener('click', function (event) {
    var button = event.target.closest('button[data-filter]');
    if (!button) return;
    var on = button.getAttribute('aria-pressed') !== 'true';
    box.querySelectorAll('button').forEach(function (b) { b.setAttribute('aria-pressed', 'false'); });
    if (on) button.setAttribute('aria-pressed', 'true');
    rows.forEach(function (row) {
      row.hidden = on && row.getAttribute('data-review-key') !== button.getAttribute('data-filter');
    });
  });
})();
