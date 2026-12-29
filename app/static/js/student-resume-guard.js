// 12-02 走查（清單第 25 項）：實習履歷
// 1. 全頁編輯時浮在上方的存檔訊息，點一下收起（CSS 在 student-resume-guard.css）。
// 2. 改了還沒存就離開（換頁、關分頁），先問一次；按「儲存草稿」等送出時不問。唯讀與試填模式本來就不存，不問。
(function () {
  function dismiss(event) {
    if (!document.documentElement.classList.contains("rz-zoom-on")) return;
    var box = event.target.closest && event.target.closest("[data-rz-msg], .flash-stack");
    if (box && !event.target.closest("a, button")) box.classList.add("is-dismissed");
  }
  document.addEventListener("click", dismiss);

  var form = document.querySelector("[data-resume-form]");
  if (!form || !form.querySelector('button[name="action"][value="save"]')) return;
  var dirty = false;
  function mark(event) {
    var el = event.target;
    if (el && (el.form === form || (el.closest && el.closest("[data-resume-form]") === form))) dirty = true;
  }
  document.addEventListener("input", mark, true);
  document.addEventListener("change", mark, true);
  document.addEventListener("submit", function (event) { if (event.target === form) dirty = false; }, true);
  // 3. 12-28 測試報告 F030：有欄位格式不對時瀏覽器會擋下送出，原本只閃一個小框 → 頁面上寫清楚是哪一格、要怎麼填，改好就收起
  var note = null, bad = null;
  form.addEventListener("invalid", function (event) {
    if (bad && !bad.validity.valid) return;   // 一次只說第一格
    bad = event.target;
    if (!note) {
      note = document.createElement("p");
      note.className = "alert rz-invalid"; note.setAttribute("role", "alert");
      form.appendChild(note);
    }
    var name = bad.getAttribute("aria-label") || (bad.labels && bad.labels[0] && bad.labels[0].textContent.trim()) || "這一格";
    note.textContent = "還沒有存：「" + name.slice(0, 30) + "」" + (bad.title || bad.validationMessage);
    note.hidden = false;
  }, true);
  document.addEventListener("input", function () { if (bad && bad.validity.valid) { bad = null; note.hidden = true; } });
  window.addEventListener("beforeunload", function (event) {
    if (!dirty) return;
    event.preventDefault();
    event.returnValue = "實習履歷有還沒儲存的修改，確定要離開嗎？";
    return event.returnValue;
  });
})();
