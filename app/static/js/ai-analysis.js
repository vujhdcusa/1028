/* F4：按下「請 AI 寫草稿」時跳出「AI 分析中」視窗，列出這次會用到的資料名稱。
   名單來自頁面上的 #ai-analysis-data（只有名稱與筆數）。表單照原本方式送出，頁面跳轉前視窗都開著。
   12-22：視窗上半部的步驟、每一段的字數、回報紀錄，都是每秒向伺服器問來的（GET …/generate/progress），
   伺服器沒回報就不會往前；只有「已等幾秒」是瀏覽器自己數的。名單一筆一筆出現只是出場動畫，不代表進度。 */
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
  function say(done, total) { progress.textContent = total ? "這次會用到的資料（" + total + " 筆）：" : ""; }

  // ── 伺服器實際回報的進度 ──
  var wait = dialog.querySelector("[data-ai-wait]");
  var POLL_MS = 1000;
  var LATE_SECONDS = 60;
  var pollTimer = null, tickTimer = null, startedAt = 0, lastOk = 0, misses = 0, shownEvents = 0;
  function newToken() {
    var bytes = new Uint8Array(18);
    window.crypto.getRandomValues(bytes);
    return Array.prototype.map.call(bytes, function (b) { return ("0" + b.toString(16)).slice(-2); }).join("");
  }
  function seconds(value) { return value == null ? "" : (value < 10 ? value.toFixed(1) : Math.round(value)) + " 秒"; }
  var lastChars = -1, lastCharsAt = 0;
  function render(data) {
    var steps = wait.querySelector("[data-ai-steps]");
    steps.textContent = "";
    data.stages.forEach(function (stage) {
      if (stage.state === "skipped") return;
      var li = add(steps, "li", "");
      li.className = stage.state === "done" ? "is-done" : (stage.state === "now" ? "is-now" : "");
      add(li, "i", "");
      add(li, "span", stage.label + (stage.detail ? "（" + stage.detail + "）" : ""));
      add(li, "time", stage.state === "todo" ? "" : (stage.state === "now" ? "已 " : "") + seconds(stage.seconds));
      // 12-22：格子只照伺服器回報的段落畫（AI 寫幾段就幾格）。原本先照學校章節預畫 8 格，
      // 但 AI 自己決定寫幾段、標題也自己取，寫完時後面幾格沒亮，看起來像沒寫完。
      if (stage.key === "writing" && stage.state !== "todo") {
        var grid = add(li, "div", "");
        grid.className = "ai-wait__paras";
        data.paragraphs.forEach(function (got, index) {
          var cell = add(grid, "div", "");
          add(cell, "span", "第 " + (index + 1) + " 段　" + got.title + " · " + got.chars + " 字");
          add(cell, "i", "");
          cell.className = "is-filled";
          cell.title = got.at + " 伺服器回報";
        });
        if (stage.state === "now") {   // 還在寫：多一格「正在寫」，寫完那一段才會變成上面的實心格
          var next = add(grid, "div", "");
          add(next, "span", "正在寫第 " + (data.paragraphs.length + 1) + " 段…");
          add(next, "i", "");
          next.className = "is-writing";
        }
      }
    });
    var live = wait.querySelector("[data-ai-live]");
    var writing = data.stages.filter(function (stage) { return stage.key === "writing" && stage.state === "now"; })[0];
    if (data.done) live.textContent = data.ok ? "寫好了，正在打開草稿…" : "這次沒有完成，稍後會顯示原因。";
    else if (writing && data.streaming && data.chars) {
      // 字數是伺服器收到的實際數字；幾秒沒變就照實說 AI 停住了，不假裝還在跑
      if (data.chars !== lastChars) { lastChars = data.chars; lastCharsAt = Date.now(); }
      var quiet = Math.round((Date.now() - lastCharsAt) / 1000);
      live.textContent = "AI 目前已回 " + data.chars + " 個字，寫完 " + data.paragraphs.length + " 段。" + (quiet >= 5 ? "AI 已經 " + quiet + " 秒沒有送新的字。" : "");
      live.classList.toggle("is-quiet", quiet >= 5);
    }
    else if (writing && data.streaming) live.textContent = "AI 還沒開始回字" + (writing.seconds > 15 ? "（第一次使用要先載入模型，可能要一兩分鐘）" : "") + "。";
    else if (writing) live.textContent = "這個 AI 是整份寫完才一起送回來，所以要等到最後才會看到每一段。";
    else live.textContent = "";
    var log = wait.querySelector("[data-ai-log]");
    for (; shownEvents < data.events.length; shownEvents++) {
      add(log, "li", data.events[shownEvents].at + "　" + data.events[shownEvents].text);
    }
  }
  function tick() {
    var waited = Math.floor((Date.now() - startedAt) / 1000);
    wait.querySelector("[data-ai-elapsed]").textContent = "已等 " + waited + " 秒" + (waited >= LATE_SECONDS ? "，比平常久" : "");
    var heard = wait.querySelector("[data-ai-heard]");
    wait.classList.toggle("is-late", waited >= LATE_SECONDS && misses < 3);
    wait.classList.toggle("is-lost", misses >= 3);
    if (misses >= 3) heard.textContent = "連不上伺服器，可能斷線了";
    else if (lastOk) heard.textContent = "網站 " + Math.max(0, Math.round((Date.now() - lastOk) / 1000)) + " 秒前回報過，沒有當掉";
    else heard.textContent = "";
  }
  function poll(token) {
    fetch(wait.dataset.progressUrl + "?token=" + token, { credentials: "same-origin", cache: "no-store", headers: { Accept: "application/json" } })
      .then(function (response) { if (!response.ok) throw new Error(response.status); return response.json(); })
      .then(function (data) { misses = 0; lastOk = Date.now(); wait.hidden = false; render(data); })
      .catch(function () { misses += 1; });
  }
  function startWait(form) {
    if (!wait || !window.fetch || !window.crypto || !window.crypto.getRandomValues) return;
    var token = newToken();
    var field = form.querySelector('input[name="progress_token"]');
    if (!field) { field = document.createElement("input"); field.type = "hidden"; field.name = "progress_token"; form.appendChild(field); }
    field.value = token;
    startedAt = Date.now(); lastOk = 0; misses = 0; shownEvents = 0; lastChars = -1;
    wait.hidden = true;
    wait.querySelector("[data-ai-log]").textContent = "";
    pollTimer = window.setInterval(function () { poll(token); }, POLL_MS);
    tickTimer = window.setInterval(tick, 500);
  }
  function stopWait() {
    if (pollTimer) { window.clearInterval(pollTimer); pollTimer = null; }
    if (tickTimer) { window.clearInterval(tickTimer); tickTimer = null; }
  }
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
    stopWait();
    if (dialog.open) dialog.close();
  }

  forms.forEach(function (form) { form.addEventListener("submit", function (event) {
    var submitter = event.submitter;
    // 「自己寫草稿（不使用 AI）」換了送出位置，不跳視窗
    if (submitter && submitter.getAttribute("formaction")) return;
    if (event.defaultPrevented) return;  // 確認視窗按了取消：沒有送出，就不跳視窗
    if (!dialog.showModal || dialog.open) return;
    startWait(form);
    start();
    dialog.showModal();
    if (title) title.focus();
  }); });
  // 送出中不讓 Esc 關掉；等了一分鐘後才可以
  dialog.addEventListener("cancel", function (event) { if (!canClose) event.preventDefault(); else stop(); });
  closeButton.addEventListener("click", stop);
  window.addEventListener("pageshow", stop);  // 按「上一頁」回來時收起
})();
