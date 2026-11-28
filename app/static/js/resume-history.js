// 實習履歷：上一步／下一步（2026-11-26，照備審 autobiography-preview-mode.js 的做法）。
// 記錄文字框、段落、單選、勾選的修改；連續打字 1 秒內算同一步，最多記 100 步。
// 圖片、PDF 不在紀錄裡（它們有自己的「不放」「轉 90 度」按鈕）。
(function () {
  "use strict";
  var form = document.querySelector("[data-resume-form]");
  var buttons = document.querySelectorAll("[data-resume-history]");
  if (!form || !buttons.length) return;
  var undo = [];
  var redo = [];
  var lastText = new WeakMap();   // 文字欄位上一次的內容
  var lastRadio = {};             // 單選題目前選的值（依 name）
  var lastPush = { target: null, time: 0 };
  var restoring = false;
  var status = form.querySelector("[data-resume-count]");

  function isText(el) {
    return (el.tagName === "TEXTAREA" || (el.tagName === "INPUT" && /^(text|email|tel|number|search|url)$/.test(el.type || "text")))
      && el.name && !el.readOnly;
  }
  function radioValue(name) {
    var checked = form.querySelector('input[type="radio"][name="' + CSS.escape(name) + '"]:checked');
    return checked ? checked.value : "";
  }
  form.querySelectorAll('input[type="radio"]').forEach(function (r) { if (r.checked) lastRadio[r.name] = r.value; });

  function refresh() {
    buttons.forEach(function (b) { b.disabled = !(b.dataset.resumeHistory === "undo" ? undo : redo).length; });
  }
  function push(change) {
    undo.push(change);
    if (undo.length > 100) undo.shift();
    redo.length = 0;
    refresh();
  }

  // 使用者打字前記下原本的內容（程式用 .value 改過、沒發事件的欄位也會對）
  form.addEventListener("beforeinput", function (e) {
    if (isText(e.target)) lastText.set(e.target, e.target.value);
  });
  form.addEventListener("input", function (e) {
    var el = e.target;
    if (restoring || !isText(el)) return;
    var before = lastText.has(el) ? lastText.get(el) : el.defaultValue;
    if (el.value === before) return;
    var now = Date.now();
    if (lastPush.target !== el || now - lastPush.time > 1000) push({ kind: "text", el: el, value: before });
    else { redo.length = 0; refresh(); }
    lastPush = { target: el, time: now };
    lastText.set(el, el.value);
  });
  form.addEventListener("change", function (e) {
    var el = e.target;
    if (restoring || el.tagName !== "INPUT") return;
    if (el.type === "checkbox") push({ kind: "check", el: el, value: !el.checked });
    else if (el.type === "radio") {
      var before = lastRadio[el.name] || "";
      lastRadio[el.name] = el.value;
      if (before !== el.value) push({ kind: "radio", name: el.name, value: before });
    } else return;
    lastPush = { target: null, time: 0 };
  });

  function current(change) {
    if (change.kind === "text") return { kind: "text", el: change.el, value: change.el.value };
    if (change.kind === "check") return { kind: "check", el: change.el, value: change.el.checked };
    return { kind: "radio", name: change.name, value: radioValue(change.name) };
  }
  function apply(change) {
    var target;
    if (change.kind === "text") {
      target = change.el;
      target.value = change.value;
      lastText.set(target, change.value);
      target.dispatchEvent(new Event("input", { bubbles: true }));   // 更新字數、預覽
    } else if (change.kind === "check") {
      target = change.el;
      target.checked = change.value;
      target.dispatchEvent(new Event("change", { bubbles: true }));  // 例如「這一頁放進履歷」要跟著顯示或隱藏
    } else {
      var radios = form.querySelectorAll('input[type="radio"][name="' + CSS.escape(change.name) + '"]');
      radios.forEach(function (r) { r.checked = r.value === change.value; if (r.checked) target = r; });
      lastRadio[change.name] = change.value;
      target = target || radios[0];
      if (target) target.dispatchEvent(new Event("change", { bubbles: true }));
    }
    return target;
  }
  function step(from, to, word) {
    var change = from.pop();
    if (!change) return;
    to.push(current(change));
    restoring = true;
    var target = apply(change);
    restoring = false;
    lastPush = { target: null, time: 0 };
    if (target && target.offsetParent) target.scrollIntoView({ block: "nearest" });
    if (status) status.textContent = "已" + word + "一步，記得按「儲存草稿」";
    refresh();
  }
  buttons.forEach(function (b) {
    b.addEventListener("click", function () {
      if (b.dataset.resumeHistory === "undo") step(undo, redo, "復原");
      else step(redo, undo, "重做");
    });
  });
  // 鍵盤：Ctrl+Z／Ctrl+Y（或 Ctrl+Shift+Z）。
  // 11-29 改：文字框裡也用這裡的紀錄（拖卡片進來時程式改了內容，瀏覽器自己的復原紀錄會被清掉，按了沒反應）。
  // 這裡沒有紀錄可退時才交給瀏覽器，避免一次退兩步。
  document.addEventListener("keydown", function (e) {
    if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
    var key = e.key.toLowerCase();
    var isUndo = key === "z" && !e.shiftKey;
    var isRedo = key === "y" || (key === "z" && e.shiftKey);
    if (!isUndo && !isRedo) return;
    if (!form.contains(e.target) && e.target !== document.body) return;
    var stack = isUndo ? undo : redo;
    if (!stack.length) return;
    e.preventDefault();
    if (isUndo) step(undo, redo, "復原"); else step(redo, undo, "重做");
  });
  refresh();
})();
