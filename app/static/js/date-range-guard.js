/* 12-02 使用者：「開始日期是明天、結束日期是昨天，怎麼能選？請設防呆」——月曆以外，全站有起訖日期的表單也一樣處理。
   用法：結束欄位加 data-range-start="開始欄位的 name"（同一個表單裡），可再加 data-range-label="報名截止日"、data-range-start-label="報名開始日" 讓說明更清楚。
   ・結束欄位的最早可選日跟著開始走；
   ・開始改到結束之後 → 結束欄位清掉（必填的就改成跟開始同一天），欄位下面說一句為什麼；
   ・自己選了比開始早的結束 → 欄位馬上變紅、寫原因，送出按不出去。伺服器端另外也會擋。
   月曆的行程表單另外在 js/schedule-month.js 處理（還有時間）。 */
(function () {
  "use strict";
  function note(input, text, bad) {
    var holder = input.closest("label") || input.parentNode;
    var box = holder.querySelector(":scope > [data-range-note]");
    if (!box) {
      box = document.createElement("small");
      box.className = "field-error";
      box.setAttribute("data-range-note", "");
      box.setAttribute("data-no-tip", "");
      box.setAttribute("role", "status");
      box.style.display = "block";
      holder.appendChild(box);
    }
    box.textContent = text;
    box.hidden = !text;
    if (bad) input.setAttribute("aria-invalid", "true"); else input.removeAttribute("aria-invalid");
  }
  function check(end, changed, done) {
    var form = end.form;
    var start = form && form.elements.namedItem(end.getAttribute("data-range-start"));
    if (!start || !start.value) { end.setCustomValidity(""); note(end, "", false); return; }
    if (!end.hasAttribute("data-base-min")) end.setAttribute("data-base-min", end.min || "");
    var base = end.getAttribute("data-base-min");
    end.min = start.value > base ? start.value : base;
    var label = end.getAttribute("data-range-label") || "結束日期";
    var startLabel = end.getAttribute("data-range-start-label") || "開始日期";
    var msg = "", bad = false;
    if (end.value && end.value < start.value) {
      if (done && changed === start) {
        end.value = end.required ? start.value : "";
        msg = startLabel + "改成 " + start.value + "，原本的" + label + "比它早，" + (end.required ? "已改成同一天。" : "已清掉，請重選。");
      } else {
        msg = label + "不能早於 " + start.value + "。";
        bad = true;
      }
    }
    end.setCustomValidity(bad ? msg : "");
    note(end, msg, bad);
  }
  function handle(event) {
    var target = event.target;
    if (!target.form) return;
    target.form.querySelectorAll("[data-range-start]").forEach(function (end) {
      if (end === target || end.getAttribute("data-range-start") === target.name) check(end, target, event.type === "change");
    });
  }
  document.addEventListener("change", handle);
  document.addEventListener("input", handle);
  document.querySelectorAll("[data-range-start]").forEach(function (end) { check(end, null, false); });
})();
