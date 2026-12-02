// 行事曆月曆的少量互動（沒有 JavaScript 時，連結與「套用」按鈕照樣能用）：
// 1. 勾選分類立刻篩選；2. 點日期只換掉旁邊的詳情，不重新整理整頁、不跳位置；
// 3. 「＋ 新增行程」打開表單並把游標放進名稱欄；4. 刪除前再確認一次；5. 列印。
(function () {
  var root = document.querySelector("[data-schedule-month]");
  if (!root) return;
  root.classList.add("has-js");
  var pushed = false;

  document.querySelectorAll("[data-print-calendar]").forEach(function (button) {
    button.addEventListener("click", function () { window.print(); });
  });

  // 手機：「看整月」展開或收合月曆（寬螢幕本來就看得到，這顆鈕不顯示）
  var toggle = root.querySelector("[data-month-toggle]");
  function setMonth(open) {
    root.classList.toggle("is-month-open", open);
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
    toggle.firstElementChild.textContent = open ? "收起整月" : "看整月";
    toggle.lastElementChild.textContent = open ? "▴" : "▾";
  }
  if (toggle) {
    toggle.addEventListener("click", function () { setMonth(!root.classList.contains("is-month-open")); });
    setMonth(root.classList.contains("is-month-open"));
    // 換月份、套用分類後回到頁面：手機直接停在月曆那裡，不要停在上面的清單
    if (location.hash === "#schedule-month" && root.classList.contains("is-month-open") && toggle.offsetParent) {
      window.addEventListener("load", function () { toggle.scrollIntoView({ block: "start" }); });
    }
  }

  var form = root.querySelector("[data-month-filter]");
  if (form) {
    form.addEventListener("change", function (event) {
      if (event.target && event.target.name === "show") form.submit();
    });
  }

  function openAdd(focus) {
    var add = root.querySelector("#new-calendar-event");
    if (!add) return;
    add.open = true;
    add.scrollIntoView({ behavior: "smooth", block: "nearest" });
    if (focus) {
      var title = add.querySelector('input[name="title"]');
      if (title) title.focus({ preventScroll: true });
    }
  }

  function detailIsBeside() {
    var detail = root.querySelector("[data-month-detail]");
    var grid = root.querySelector(".smonth__grid");
    return detail && grid && detail.getBoundingClientRect().left >= grid.getBoundingClientRect().right - 10;
  }

  function loadDay(url) {
    fetch(url, { headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" })
      .then(function (response) {
        if (!response.ok) throw new Error(response.status);
        return response.text();
      })
      .then(function (html) {
        var doc = new DOMParser().parseFromString(html, "text/html");
        var fresh = doc.querySelector("[data-month-detail]");
        var current = root.querySelector("[data-month-detail]");
        if (!fresh || !current) { window.location.href = url; return; }
        current.innerHTML = fresh.innerHTML;
        // 月曆格子的選取框、篩選表單裡記住的日期，一起換成新的
        var freshCells = doc.querySelectorAll(".smonth__cell");
        root.querySelectorAll(".smonth__cell").forEach(function (cell, index) {
          var other = freshCells[index];
          if (!other) return;
          cell.classList.toggle("is-selected", other.classList.contains("is-selected"));
          if (other.hasAttribute("aria-current")) cell.setAttribute("aria-current", "date");
          else cell.removeAttribute("aria-current");
        });
        var freshFilter = doc.querySelector("[data-month-filter]");
        if (freshFilter && form) {
          var day = form.querySelector('input[name="day"]');
          var freshDay = freshFilter.querySelector('input[name="day"]');
          if (day) day.remove();
          if (freshDay) form.insertBefore(freshDay, form.querySelector('input[name="filtered"]'));
        }
        history.pushState({ calendarDay: true }, "", url);
        pushed = true;
        if (!detailIsBeside()) current.scrollIntoView({ behavior: "smooth", block: "start" });
      })
      .catch(function () { window.location.href = url; });
  }

  root.addEventListener("click", function (event) {
    var opener = event.target.closest("[data-open-add]");
    if (opener) { event.preventDefault(); openAdd(true); return; }
    var link = event.target.closest("a[data-day-link]");
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    loadDay(link.href);
  });

  // 「接下來」與月曆連動：同一個月才有那一格，指到就標出來（11-26 方案 A）
  root.querySelectorAll("[data-jump]").forEach(function (item) {
    var cell = root.querySelector('.smonth__cell[data-day="' + item.getAttribute("data-jump") + '"]');
    if (!cell) return;
    function on() { cell.classList.add("is-hinted"); }
    function off() { cell.classList.remove("is-hinted"); }
    item.addEventListener("mouseenter", on);
    item.addEventListener("focus", on);
    item.addEventListener("mouseleave", off);
    item.addEventListener("blur", off);
  });

  // 學生的「列印與同步」選單：選了其中一項就收起來
  root.querySelectorAll(".smonth__menu").forEach(function (menu) {
    menu.addEventListener("click", function (event) {
      if (event.target.closest(".smonth__menu-list a, .smonth__menu-list button")) menu.open = false;
    });
  });

  // 從選單跳到收起來的區塊（二技日程）時，自動展開
  function openTarget() {
    var target = location.hash && document.getElementById(location.hash.slice(1));
    var fold = target && target.querySelector("details[data-fold]");
    if (fold) fold.open = true;
  }
  window.addEventListener("hashchange", openTarget);
  openTarget();

  root.addEventListener("submit", function (event) {
    if (event.target.matches("[data-confirm-delete]") && !window.confirm("確定要刪除這筆行程嗎？刪除後無法復原。")) {
      event.preventDefault();
    }
  });

  // 只有點過日期（換過網址）才在「上一頁」時重新載入，避免影響頁面上其他錨點連結
  window.addEventListener("popstate", function () { if (pushed) window.location.reload(); });
})();

// 12-01 使用者：「今天這個時間之前的時間不能打」。日期選今天時，開始時間最早只能選現在（後端另外會擋）。
(function () {
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function sync(form) {
    var day = form.querySelector('input[name="day"]');
    var time = form.querySelector('input[name="time"]');
    if (!day || !time) return;
    var now = new Date();
    var today = now.getFullYear() + "-" + pad(now.getMonth() + 1) + "-" + pad(now.getDate());
    if (day.value === today && time.defaultValue === "") time.min = pad(now.getHours()) + ":" + pad(now.getMinutes());
    else time.removeAttribute("min");
  }
  // 詳細面板是動態載入的，所以在整頁監聽
  function handle(event) {
    var form = event.target.closest && event.target.closest("form");
    if (form) sync(form);
  }
  document.addEventListener("input", handle);
  document.addEventListener("focusin", handle);
  document.querySelectorAll("form").forEach(sync);
})();

// 12-02 走查（清單第 16 項）：結束日期不能早於開始日期、同一天的結束時間不能早於開始時間。
// 12-02 使用者：「開始日期是明天、結束日期是昨天，怎麼能選？」——原本只在按儲存時才跳瀏覽器小框，選的當下看不出來。改成：
//   ・改開始日期／時間後，原本的結束日期／時間變成比開始早 → 直接清掉結束欄位，欄位下面說一句為什麼；
//   ・自己選了比開始早的結束日期／時間 → 欄位馬上變紅、下面寫原因，儲存按不出去（後端 student_calendar.fields 也會擋）。
(function () {
  function note(input, text) {
    var label = input.closest("label") || input.parentNode;
    var box = label.querySelector("[data-range-note]");
    if (!box) {
      box = document.createElement("small");
      box.className = "field-error";
      box.setAttribute("data-range-note", "");
      box.setAttribute("data-no-tip", "");
      box.setAttribute("role", "status");
      box.style.display = "block";
      label.appendChild(box);
    }
    box.textContent = text;
    box.hidden = !text;
    input.toggleAttribute("aria-invalid", !!text && text.indexOf("已清掉") < 0);
  }
  function check(form, changed, done) {
    var day = form.querySelector('input[name="day"]');
    var endDay = form.querySelector('input[name="end_day"]');
    var time = form.querySelector('input[name="time"]');
    var endTime = form.querySelector('input[name="end_time"]');
    if (!day || !endDay) return;
    if (!endDay.dataset.baseMin) endDay.dataset.baseMin = endDay.min || "";
    // 結束日期的最早可選日跟著開始日期走
    endDay.min = day.value && day.value > endDay.dataset.baseMin ? day.value : endDay.dataset.baseMin;
    var dayMsg = "";
    if (endDay.value && day.value && endDay.value < day.value) {
      if (done && changed === day) {   // 開始日期選好、往後改了，舊的結束日期不能用了 → 清掉（打字途中不清）
        endDay.value = "";
        dayMsg = "開始日期改成 " + day.value + "，原本的結束日期比它早，已清掉；跨天的話請重選。";
      } else {
        dayMsg = "結束日期不能早於開始日期（" + day.value + "）。";
      }
    }
    endDay.setCustomValidity(dayMsg && dayMsg.indexOf("已清掉") < 0 ? dayMsg : "");
    note(endDay, dayMsg);
    if (time && endTime) {
      var sameDay = !endDay.value || endDay.value === day.value;
      var timeMsg = "";
      if (sameDay && time.value && endTime.value && endTime.value < time.value) {
        if (done && (changed === time || changed === day || changed === endDay)) {
          endTime.value = "";
          timeMsg = "開始時間改成 " + time.value + "，原本的結束時間比它早，已清掉。";
        } else {
          timeMsg = "結束時間不能早於開始時間（" + time.value + "）。";
        }
      }
      endTime.setCustomValidity(timeMsg && timeMsg.indexOf("已清掉") < 0 ? timeMsg : "");
      note(endTime, timeMsg);
    }
  }
  function handle(event) {
    var form = event.target.closest && event.target.closest("form");
    if (form) check(form, event.target, event.type === "change");
  }
  document.addEventListener("change", handle);
  document.addEventListener("input", handle);
  document.querySelectorAll("form").forEach(function (form) { check(form, null, false); });
})();
