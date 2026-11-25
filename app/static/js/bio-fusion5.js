/* 融合 5 版面（2026-11-26）：目錄收起／展開、右側圖示軌開關面板、「到最底／回到頂端」。
   面板預設不開；打開時佔一欄（電腦、平板）或從下方拉起（手機），不蓋住紙面。
   既有的 A4 編輯程式（autobiography-preview-mode.js）照舊處理存檔、上一步、放入章節。 */
(function () {
  "use strict";
  var page = document.querySelector("[data-f5]");
  if (!page) return;
  var panel = page.querySelector("[data-f5-panel]");
  var title = page.querySelector("[data-f5-panel-title]");
  var stage = page.querySelector("[data-a4-stage]");
  var outline = page.querySelector("#bio-outline details");
  var tocToggle = page.querySelector("[data-f5-toc]");
  var railButtons = page.querySelectorAll("[data-f5-open]");
  var names = {need: "這章需要什麼", files: "我的資料", helper: "小助手", teacher: "導師意見"};
  var wide = matchMedia("(min-width: 1100px)");

  function remember(key, value) { try { localStorage.setItem(key, value); } catch (e) { /* 私密視窗 */ } }
  function recall(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }

  // 目錄：電腦版預設展開，可收起（整欄拿掉）；平板、手機預設收起，點了從左邊拉出
  function setToc(open) {
    page.classList.toggle("f5--toc-closed", !open);
    if (tocToggle) tocToggle.setAttribute("aria-pressed", String(open));
    if (outline) outline.open = true;
  }
  setToc(wide.matches && recall("f5-toc") !== "closed");
  if (tocToggle) {
    tocToggle.addEventListener("click", function (event) {
      event.preventDefault();
      var open = page.classList.contains("f5--toc-closed");
      setToc(open);
      if (wide.matches) remember("f5-toc", open ? "open" : "closed");
    });
  }
  if (outline) {
    outline.addEventListener("click", function (event) {
      var link = event.target.closest("a[href^='#']");
      if (!link) return;
      var target = page.querySelector(link.getAttribute("href"));
      if (target) { event.preventDefault(); target.scrollIntoView({block: "start", behavior: "smooth"}); }
      if (!wide.matches) setToc(false);
    });
  }

  // 圖示軌：點一下開面板，再點同一個就收起
  function openPanel(name) {
    var current = panel.hidden ? null : panel.dataset.section;
    var next = current === name ? null : name;
    panel.hidden = !next;
    page.classList.toggle("f5--panel-open", !!next);
    if (next) {
      panel.dataset.section = next;
      panel.querySelectorAll("[data-f5-section]").forEach(function (section) {
        section.hidden = section.dataset.f5Section !== next;
      });
      if (title) title.textContent = names[next];
      if (!wide.matches) setToc(false);
    }
    railButtons.forEach(function (button) {
      button.setAttribute("aria-pressed", String(button.dataset.f5Open === next));
    });
  }
  railButtons.forEach(function (button) {
    button.addEventListener("click", function () { openPanel(button.dataset.f5Open); });
  });
  var close = panel && panel.querySelector("[data-material-close]");
  if (close) {
    close.addEventListener("click", function () {
      page.classList.remove("f5--panel-open");
      railButtons.forEach(function (button) { button.setAttribute("aria-pressed", "false"); });
    });
  }
  // 「導師意見」完整內容（接受／不接受建議）目前在文字編輯區的導師分頁
  var teacher = page.querySelector("[data-f5-open-teacher]");
  if (teacher) {
    teacher.addEventListener("click", function () {
      var toEditor = document.querySelector("[data-bio-view='editor']");
      if (toEditor) toEditor.click();
      var tab = document.querySelector(".bio-aside-tab-btn[data-tab='teacher']");
      if (tab) tab.click();
    });
  }

  // 右下角：捲到一半顯示「到最底」，接近底部換成「回到頂端」
  var jump = page.querySelector("[data-f5-jump]");
  if (stage && jump) {
    var update = function () {
      var max = stage.scrollHeight - stage.clientHeight;
      if (max < 200) { jump.hidden = true; return; }
      var nearEnd = stage.scrollTop > max - 120;
      jump.hidden = stage.scrollTop < 120 && !nearEnd ? true : false;
      jump.textContent = nearEnd ? "↑ 回到頂端" : "↓ 到最底";
      jump.dataset.direction = nearEnd ? "top" : "bottom";
    };
    stage.addEventListener("scroll", update, {passive: true});
    jump.addEventListener("click", function () {
      stage.scrollTo({top: jump.dataset.direction === "top" ? 0 : stage.scrollHeight, behavior: "smooth"});
    });
    update();
  }

  // 融合 5 第 2 項：「送給導師」先跳出檢查清單；「先去補」跳到第一個要補的地方，「還是送出」照舊送審，不擋。
  var send = page.querySelector("[data-f5-send]");
  var dialog = page.querySelector("[data-f5-send-dialog]");
  if (send && dialog) {
    var unsaved = dialog.querySelector("[data-f5-unsaved]");
    if (!unsaved) {
      unsaved = document.createElement("p");
      unsaved.className = "f5-send__warn";
      unsaved.setAttribute("data-f5-unsaved", "");
      unsaved.hidden = true;
      unsaved.textContent = "你有還沒儲存的修改；導師只會看到儲存過的版本，請先按「存成新版本」。";
      dialog.insertBefore(unsaved, dialog.querySelector(".f5-send__note"));
    }
    var status = page.querySelector("[data-inline-status]");
    var showDialog = function (open) {
      dialog.hidden = !open;
      send.setAttribute("aria-expanded", String(open));
      if (open) {
        unsaved.hidden = !(status && /未儲存/.test(status.textContent));
        var first = dialog.querySelector("button, a");
        if (first) first.focus();
      }
    };
    send.addEventListener("click", function () { showDialog(dialog.hidden); });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !dialog.hidden) { showDialog(false); send.focus(); }
    });
    document.addEventListener("click", function (event) {
      if (!dialog.hidden && !event.target.closest(".f5-send")) showDialog(false);
    });
    var closeBtn = dialog.querySelector("[data-f5-send-close]");
    if (closeBtn) closeBtn.addEventListener("click", function () { showDialog(false); send.focus(); });
    var fix = dialog.querySelector("[data-f5-go-fix]");
    if (fix) {
      fix.addEventListener("click", function () {
        showDialog(false);
        var fields = Array.prototype.slice.call(page.querySelectorAll("textarea.pv-inline-text"));
        var target = fields.find(function (f) { return f.value.indexOf("【請補") >= 0; })
          || fields.find(function (f) { return !f.value.trim(); });
        var phrase = "【請補";
        var sentence = fix.dataset.firstUnsupported;
        if (!target && sentence) {
          target = fields.find(function (f) { return f.value.indexOf(sentence) >= 0; });
          phrase = sentence;
        }
        if (!target) return;
        target.scrollIntoView({block: "center", behavior: "smooth"});
        var at = target.value.indexOf(phrase);
        target.focus({preventScroll: true});
        if (at >= 0) {
          var end = phrase === sentence ? at + sentence.length : (target.value.indexOf("】", at) + 1 || at);
          target.setSelectionRange(at, end);
        }
      });
    }
  }
})();

/* 融合 5 第 3 項：上方「【請補】N ↓」— 數紙上還有幾處【請補】，點一下跳到下一個並選起來。 */
(function () {
  "use strict";
  var page = document.querySelector("[data-f5]");
  var button = page && page.querySelector("[data-f5-blank]");
  if (!button) return;
  var count = button.querySelector("[data-f5-blank-n]");
  var MARK = "【請補";
  function fields() { return Array.prototype.slice.call(page.querySelectorAll("textarea.pv-inline-text")); }
  function spots() {
    var list = [];
    fields().forEach(function (field) {
      var at = field.value.indexOf(MARK);
      while (at >= 0) {
        var end = field.value.indexOf("】", at);
        list.push({field: field, start: at, end: end < 0 ? at + MARK.length : end + 1});
        at = field.value.indexOf(MARK, at + 1);
      }
    });
    return list;
  }
  function refresh() {
    var n = spots().length;
    count.textContent = n;
    button.hidden = n === 0;
  }
  var last = -1;
  button.addEventListener("click", function () {
    var list = spots();
    if (!list.length) { refresh(); return; }
    last = (last + 1) % list.length;
    var spot = list[last];
    spot.field.scrollIntoView({block: "center", behavior: "smooth"});
    spot.field.focus({preventScroll: true});
    spot.field.setSelectionRange(spot.start, spot.end);
    button.setAttribute("aria-label", "第 " + (last + 1) + "／" + list.length + " 個【請補】，再按跳到下一個");
  });
  page.addEventListener("input", function (event) {
    if (event.target.matches("textarea.pv-inline-text")) refresh();
  });
  refresh();
})();

/* 融合 5 第 4 項：每段下方的「證據章」（點開看這段的根據）＋「找不到根據」的句子。
   證據與疑點是上次儲存時系統檢查的結果（autobiography_review）；改字後要存檔才會重新檢查。只在螢幕顯示，不會印出。 */
var F5 = (function () {
  var node = document.getElementById("f5-data");
  try { return node ? JSON.parse(node.textContent) : {}; } catch (e) { return {}; }
})();
(function () {
  "use strict";
  var page = document.querySelector("[data-f5]");
  if (!page || !F5.paragraphs) return;
  page.querySelectorAll("[data-inline-paragraph]").forEach(function (paragraph) {
    var info = F5.paragraphs[paragraph.dataset.inlineParagraph];
    var field = paragraph.previousElementSibling;
    if (!info || !field || !field.matches("textarea.pv-inline-text")) return;
    if (!info.evidence.length && !info.unsupported.length) return;
    var box = document.createElement("div");
    box.className = "f5-marks";
    box.setAttribute("data-f5-marks", paragraph.dataset.inlineParagraph);
    if (info.evidence.length) {
      var row = document.createElement("div");
      row.className = "f5-marks__row";
      var label = document.createElement("span");
      label.className = "f5-marks__label";
      label.textContent = "根據";
      row.appendChild(label);
      info.evidence.forEach(function (item) {
        var chip = document.createElement("button");
        chip.type = "button";
        chip.className = "f5-chip";
        chip.textContent = item.id;
        chip.title = item.title;
        chip.setAttribute("aria-label", "看證據 " + item.id + "：" + item.title);
        chip.setAttribute("aria-expanded", "false");
        chip.addEventListener("click", function () {
          var open = box.querySelector(".f5-proof");
          var same = open && open.dataset.id === item.id;
          if (open) open.remove();
          box.querySelectorAll(".f5-chip").forEach(function (c) { c.setAttribute("aria-expanded", "false"); });
          if (same) return;
          var card = document.createElement("div");
          card.className = "f5-proof";
          card.dataset.id = item.id;
          var title = document.createElement("b");
          title.textContent = item.id + "　" + item.title;
          var text = document.createElement("span");
          text.textContent = item.text + "（已確認 · 這段的根據）";
          card.appendChild(title);
          card.appendChild(text);
          box.appendChild(card);
          chip.setAttribute("aria-expanded", "true");
        });
        row.appendChild(chip);
      });
      box.appendChild(row);
    }
    info.unsupported.forEach(function (sentence) {
      var line = document.createElement("p");
      line.className = "f5-unsupported";
      line.title = "在你的資料裡找不到這件事：補一筆資料，或改寫成有根據的句子";
      var quote = document.createElement("button");
      quote.type = "button";
      quote.className = "f5-unsupported__text";
      quote.textContent = sentence;
      quote.addEventListener("click", function () {
        var at = field.value.indexOf(sentence);
        field.focus();
        if (at >= 0) field.setSelectionRange(at, at + sentence.length);
      });
      var tag = document.createElement("sup");
      tag.textContent = "找不到根據";
      line.appendChild(quote);
      line.appendChild(tag);
      box.appendChild(line);
    });
    paragraph.after(box);
  });
})();
