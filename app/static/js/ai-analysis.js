/* F4：按下「請 AI 寫草稿」時跳出「AI 分析中」視窗，一筆一筆列出正在看的資料名稱。
   名單來自頁面上的 #ai-analysis-data（只有名稱與筆數）。表單照原本方式送出，頁面跳轉前視窗都開著。 */
(function () {
  "use strict";
  // 12-02：頁面上有兩個會請 AI 寫的表單（一鍵寫初稿、回答問題後請 AI 寫），兩個都要跳視窗
  var forms = document.querySelectorAll("form[data-ai-analysis]");
  var dialog = document.querySelector("[data-ai-analysis-dialog]");
  var source = document.getElementById("ai-analysis-data");
  if (!forms.length || !dialog || !source) return;
  var data;
  try { data = JSON.parse(source.textContent); } catch (error) { return; }
  var list = dialog.querySelector("[data-ai-list]");
  var counts = dialog.querySelector("[data-ai-counts]");
  var progress = dialog.querySelector("[data-ai-progress]");
  var closeButton = dialog.querySelector("[data-ai-close]");
  var title = dialog.querySelector("#ai-dialog-title");
  var timer = null;
  var closeTimer = null;
  var canClose = false;
  var CLOSE_AFTER_MS = 60000;  // 等太久時才讓學生關掉視窗；在那之前 Esc 也擋住，免得誤關

  function reduced() {
    return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }
  function add(parent, tag, text) {
    var node = document.createElement(tag);
    node.textContent = text;
    parent.appendChild(node);
    return node;
  }
  function fillCounts() {
    counts.textContent = "";
    data.groups.forEach(function (group) { add(counts, "li", group.label + " " + group.count + " 筆"); });
  }
  function names() {
    var all = [];
    data.groups.forEach(function (group) {
      group.names.forEach(function (name) { all.push(group.label + "：" + name); });
    });
    return all;
  }
  function say(done, total) { progress.textContent = total ? "已看 " + done + "／" + total + " 筆" : ""; }
  function start() {
    var all = names();
    list.textContent = "";
    fillCounts();
    say(0, all.length);
    canClose = false;
    closeButton.hidden = true;
    closeTimer = window.setTimeout(function () { canClose = true; closeButton.hidden = false; }, CLOSE_AFTER_MS);
    if (reduced() || all.length === 0) {
      all.forEach(function (text) { add(list, "li", text); });
      say(all.length, all.length);
      return;
    }
    var index = 0;
    var step = Math.max(40, Math.min(160, Math.floor(4000 / all.length)));
    timer = window.setInterval(function () {
      if (index >= all.length) { window.clearInterval(timer); timer = null; return; }
      add(list, "li", all[index++]);
      say(index, all.length);
      list.scrollTop = list.scrollHeight;
    }, step);
  }
  function stop() {
    if (timer) { window.clearInterval(timer); timer = null; }
    if (closeTimer) { window.clearTimeout(closeTimer); closeTimer = null; }
    if (dialog.open) dialog.close();
  }

  forms.forEach(function (form) { form.addEventListener("submit", function (event) {
    var submitter = event.submitter;
    // 「自己寫草稿（不使用 AI）」換了送出位置，不跳視窗
    if (submitter && submitter.getAttribute("formaction")) return;
    if (!dialog.showModal || dialog.open) return;
    start();
    dialog.showModal();
    if (title) title.focus();
  }); });
  // 送出中不讓 Esc 關掉；等了一分鐘後才可以
  dialog.addEventListener("cancel", function (event) { if (!canClose) event.preventDefault(); else stop(); });
  closeButton.addEventListener("click", stop);
  window.addEventListener("pageshow", stop);  // 按「上一頁」回來時收起
})();
