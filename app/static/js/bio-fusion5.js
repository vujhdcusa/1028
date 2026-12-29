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
  var names = {need: "這章需要什麼", files: "我的資料", helper: "小助手", teacher: "導師意見", history: "版本紀錄"};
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
  // 視窗從電腦寬度縮到平板／手機（或反過來）時，目錄跟著收起／展開，不會蓋在紙上
  wide.addEventListener("change", function (event) { setToc(event.matches && recall("f5-toc") !== "closed"); });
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
      var target = stage && stage.querySelector(link.getAttribute("href"));
      if (!target) return;
      event.preventDefault();
      if (!wide.matches) setToc(false);
      // 12-01：整頁一起捲的版面（autobiography-scroll.css）紙張區本身不能捲，原本只捲紙張區 → 點了沒反應。
      // 紙張區能捲就捲紙張區（全螢幕 A4）；不能捲就捲整頁，章標題停在工具列下面（scroll-margin-top 已設定）
      var stageScrolls = stage.scrollHeight > stage.clientHeight + 1 && getComputedStyle(stage).overflowY !== "hidden";
      if (stageScrolls) {
        stage.scrollTop += target.getBoundingClientRect().top - stage.getBoundingClientRect().top;
      } else {
        target.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
      }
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
  // W05：平常整頁一起捲（紙張區不自己捲），只有「全景」時紙張區自己捲；兩種都算紙張區捲到哪裡
  var jump = page.querySelector("[data-f5-jump]");
  if (stage && jump) {
    var inner = function () { return stage.scrollHeight > stage.clientHeight + 2; };
    var update = function () {
      var rect = stage.getBoundingClientRect();
      var max = inner() ? stage.scrollHeight - stage.clientHeight : rect.height - innerHeight;
      var at = inner() ? stage.scrollTop : -rect.top;
      if (max < 200) { jump.hidden = true; return; }
      var nearEnd = at > max - 120;
      jump.hidden = at < 120 && !nearEnd ? true : false;
      jump.textContent = nearEnd ? "↑ 回到頂端" : "↓ 到最底";
      jump.dataset.direction = nearEnd ? "top" : "bottom";
    };
    stage.addEventListener("scroll", update, {passive: true});
    window.addEventListener("scroll", update, {passive: true});
    jump.addEventListener("click", function () {
      var up = jump.dataset.direction === "top";
      if (inner()) { stage.scrollTo({top: up ? 0 : stage.scrollHeight, behavior: "smooth"}); return; }
      var rect = stage.getBoundingClientRect();
      var bar = page.querySelector(".f5-top");
      var y = up ? rect.top - (bar ? bar.getBoundingClientRect().bottom : 0) : rect.bottom - innerHeight;
      window.scrollTo({top: scrollY + y, behavior: "smooth"});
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
        if (window.bioFold) window.bioFold.reveal(target);   // 手機收起的章先展開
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
    if (window.bioFold) window.bioFold.reveal(spot.field);   // 手機收起的章先展開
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
    if (!info.evidence.length) return;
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
    paragraph.after(box);
  });
})();

/* 融合 5 第 5 項：「@ 插入資料」— 在紙上打 @（或點每段下方的「@ 插入資料」），跳出已確認資料清單；
   ↑↓ 選、Enter 插入、Esc 取消。插入的是資料的短名稱，存檔後系統會自動對上證據章。 */
(function () {
  "use strict";
  var page = document.querySelector("[data-f5]");
  var facts = (F5 && F5.facts) || [];
  if (!page || !facts.length) return;
  var list = document.createElement("div");
  list.className = "f5-at";
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-label", "插入資料");
  list.hidden = true;
  document.body.appendChild(list);
  var field = null, from = -1, items = [], active = 0;

  function matches(query) {
    var q = query.trim();
    return facts.filter(function (f) { return !q || f.text.indexOf(q) >= 0 || f.id === q.toUpperCase(); }).slice(0, 8);
  }
  function render(query) {
    items = matches(query);
    active = 0;
    list.innerHTML = "";
    var hint = document.createElement("span");
    hint.className = "f5-at__hint";
    hint.textContent = "@" + query + "　↑↓ 選、Enter 插入、Esc 取消";
    list.appendChild(hint);
    if (!items.length) {
      var none = document.createElement("span");
      none.className = "f5-at__none";
      none.textContent = "找不到符合的已確認資料";
      list.appendChild(none);
    }
    items.forEach(function (fact, i) {
      var option = document.createElement("button");
      option.type = "button";
      option.setAttribute("role", "option");
      option.className = "f5-at__item";
      option.innerHTML = "<b></b>　<span></span>";
      option.querySelector("b").textContent = fact.id;
      option.querySelector("span").textContent = fact.short + " · " + fact.kind;
      option.addEventListener("mousedown", function (event) { event.preventDefault(); pick(i); });
      list.appendChild(option);
    });
    mark();
  }
  function mark() {
    list.querySelectorAll(".f5-at__item").forEach(function (option, i) {
      option.setAttribute("aria-selected", String(i === active));
      if (i === active) option.scrollIntoView({block: "nearest"});
    });
  }
  function place() {
    var box = field.getBoundingClientRect();
    list.style.left = Math.max(8, Math.min(box.left, innerWidth - 348)) + "px";
    list.style.top = Math.min(box.bottom + 6, innerHeight - 260) + "px";
  }
  function open(target, at) {
    field = target; from = at; list.hidden = false;
    render(field.value.slice(from + 1, field.selectionStart));
    place();
  }
  function close() { list.hidden = true; field = null; from = -1; }
  function pick(i) {
    var fact = items[i];
    if (!fact || !field) return close();
    var end = field.selectionStart;
    var target = field;
    target.value = target.value.slice(0, from) + fact.short + target.value.slice(end);
    var caret = from + fact.short.length;
    close();
    target.focus();
    target.setSelectionRange(caret, caret);
    target.dispatchEvent(new Event("input", {bubbles: true}));
    var status = page.querySelector("[data-inline-status]");
    if (status) status.textContent = "已插入 " + fact.id + "，存檔後會對上證據";
  }

  page.addEventListener("input", function (event) {
    var target = event.target;
    if (!target.matches || !target.matches("textarea.pv-inline-text")) return;
    var before = target.value.slice(0, target.selectionStart);
    var at = before.lastIndexOf("@");
    if (at >= 0 && /^@[^\s@]{0,12}$/.test(before.slice(at))) open(target, at);
    else if (!list.hidden) close();
  });
  page.addEventListener("keydown", function (event) {
    if (list.hidden || event.target !== field) return;
    if (event.key === "ArrowDown") { active = Math.min(active + 1, items.length - 1); mark(); event.preventDefault(); }
    else if (event.key === "ArrowUp") { active = Math.max(active - 1, 0); mark(); event.preventDefault(); }
    else if (event.key === "Enter") { event.preventDefault(); pick(active); }
    else if (event.key === "Escape") { event.preventDefault(); close(); }
  }, true);
  document.addEventListener("click", function (event) { if (!list.hidden && !list.contains(event.target)) close(); });
  window.addEventListener("scroll", function () { if (!list.hidden) place(); }, true);

  // 每段下方的「@ 插入資料」鈕：在游標位置打一個 @ 並打開清單
  page.querySelectorAll("textarea.pv-inline-text").forEach(function (textarea) {
    var paragraph = textarea.nextElementSibling;
    if (!paragraph || !paragraph.matches("[data-inline-paragraph]")) return;
    var box = paragraph.nextElementSibling && paragraph.nextElementSibling.matches(".f5-marks") ? paragraph.nextElementSibling : null;
    if (!box) {
      box = document.createElement("div");
      box.className = "f5-marks";
      paragraph.after(box);
    }
    var button = document.createElement("button");
    button.type = "button";
    button.className = "f5-at-btn";
    button.textContent = "@ 插入資料";
    button.addEventListener("click", function (event) {
      event.stopPropagation();
      var at = textarea.selectionEnd || textarea.value.length;
      if (document.activeElement !== textarea) at = textarea.value.length;
      textarea.value = textarea.value.slice(0, at) + "@" + textarea.value.slice(at);
      textarea.focus();
      textarea.setSelectionRange(at + 1, at + 1);
      open(textarea, at);
    });
    box.appendChild(button);
  });
})();

/* 融合 5 第 6 項：尋找（放大鏡或 Ctrl+F）。浮在紙區右上，顯示「1／3 · 第 4 頁」，上一個／下一個。
   紙上的固定文字用瀏覽器的標示功能（不改動頁面內容）；可打字的段落把框標亮並選起那段字。 */
(function () {
  "use strict";
  var page = document.querySelector("[data-f5]");
  var box = page && page.querySelector("[data-f5-find]");
  if (!box) return;
  var input = box.querySelector("[data-f5-find-input]");
  var count = box.querySelector("[data-f5-find-count]");
  var opener = page.querySelector("[data-f5-find-open]");
  var stage = page.querySelector("[data-a4-stage]");
  var canMark = typeof CSS !== "undefined" && CSS.highlights && typeof Highlight === "function";
  var hits = [], current = -1;

  function papers() { return Array.prototype.slice.call(page.querySelectorAll(".pv-paper")); }
  function pageOf(el) { var paper = el.closest(".pv-paper"); return paper ? papers().indexOf(paper) + 1 : 0; }
  function clearMarks() {
    if (canMark) { CSS.highlights.delete("f5-find"); CSS.highlights.delete("f5-find-now"); }
    page.querySelectorAll(".f5-find-hit").forEach(function (el) { el.classList.remove("f5-find-hit"); });
  }
  function collect(query) {
    var list = [];
    if (!query) return list;
    var walker = document.createTreeWalker(page.querySelector(".pv-pages") || stage, NodeFilter.SHOW_TEXT, {
      acceptNode: function (node) {
        var parent = node.parentElement;
        if (!parent || parent.closest("textarea, script, .f5-marks, [data-inline-paragraph], [hidden]")) return NodeFilter.FILTER_REJECT;
        return node.nodeValue.indexOf(query) >= 0 ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
      }
    });
    var node;
    while ((node = walker.nextNode())) {
      var at = node.nodeValue.indexOf(query);
      while (at >= 0) { list.push({node: node, start: at, el: node.parentElement}); at = node.nodeValue.indexOf(query, at + query.length); }
    }
    page.querySelectorAll("textarea.pv-inline-text").forEach(function (field) {
      var at = field.value.indexOf(query);
      while (at >= 0) { list.push({field: field, start: at, el: field}); at = field.value.indexOf(query, at + query.length); }
    });
    list.sort(function (a, b) {
      if (a.el === b.el) return a.start - b.start;
      return a.el.compareDocumentPosition(b.el) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1;
    });
    return list;
  }
  function range(hit, length) {
    var r = document.createRange();
    r.setStart(hit.node, hit.start);
    r.setEnd(hit.node, hit.start + length);
    return r;
  }
  function search() {
    var query = input.value.trim();
    clearMarks();
    hits = collect(query);
    current = hits.length ? 0 : -1;
    if (canMark && hits.length) {
      var all = new Highlight();
      hits.forEach(function (h) { if (h.node) all.add(range(h, query.length)); });
      CSS.highlights.set("f5-find", all);
    }
    show();
  }
  function show() {
    var query = input.value.trim();
    page.querySelectorAll(".f5-find-hit").forEach(function (el) { el.classList.remove("f5-find-hit"); });
    if (canMark) CSS.highlights.delete("f5-find-now");
    if (!query) { count.textContent = ""; return; }
    if (current < 0) { count.textContent = "找不到"; return; }
    var hit = hits[current];
    count.textContent = (current + 1) + "／" + hits.length + " · 第 " + pageOf(hit.el) + " 頁";
    if (hit.field) {
      hit.field.classList.add("f5-find-hit");
      hit.field.setSelectionRange(hit.start, hit.start + query.length);
    } else if (canMark) {
      CSS.highlights.set("f5-find-now", new Highlight(range(hit, query.length)));
    }
    if (window.bioFold) window.bioFold.reveal(hit.el);   // 手機收起的章先展開
    var target = hit.el.getBoundingClientRect();
    if (stage.scrollHeight > stage.clientHeight + 2) {
      var view = stage.getBoundingClientRect();
      if (target.top < view.top + 40 || target.bottom > view.bottom - 40) {
        stage.scrollTop += target.top - view.top - view.height / 3;
      }
    } else {
      // 整頁捲動：可看範圍是工具列下緣到畫面底
      var bar = page.querySelector(".f5-top");
      var top = (bar ? bar.getBoundingClientRect().bottom : 0) + box.offsetHeight;
      if (target.top < top + 40 || target.bottom > innerHeight - 80) {
        window.scrollBy(0, target.top - top - (innerHeight - top) / 3);
      }
    }
  }
  function step(delta) {
    if (!hits.length) return;
    current = (current + delta + hits.length) % hits.length;
    show();
  }
  function open() {
    box.hidden = false;
    opener.setAttribute("aria-expanded", "true");
    var selected = String(window.getSelection() || "").trim();
    if (selected && selected.length < 40) input.value = selected;
    input.focus();
    input.select();
    if (input.value) search();
  }
  function close() {
    box.hidden = true;
    opener.setAttribute("aria-expanded", "false");
    clearMarks();
    opener.focus();
  }
  opener.addEventListener("click", function () { if (box.hidden) open(); else close(); });
  var railFind = page.querySelector("[data-f5-find-rail]");   // 手機：上方一列放不下，尋找在下方圖示軌
  if (railFind) railFind.addEventListener("click", function () { if (box.hidden) open(); else close(); });
  input.addEventListener("input", search);
  input.addEventListener("keydown", function (event) {
    if (event.key === "Enter") { event.preventDefault(); step(event.shiftKey ? -1 : 1); }
    else if (event.key === "Escape") { event.preventDefault(); close(); }
  });
  box.querySelector("[data-f5-find-prev]").addEventListener("click", function () { step(-1); });
  box.querySelector("[data-f5-find-next]").addEventListener("click", function () { step(1); });
  box.querySelector("[data-f5-find-close]").addEventListener("click", close);
  document.addEventListener("keydown", function (event) {
    var panel = document.getElementById("bio-a4-panel");
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "f" && panel && !panel.hidden) {
      event.preventDefault();
      open();
    }
  });
})();

/* 融合 5 第 7 項：字數與頁數估算 — 每段「182／300 字」（超過變色），上方「全份 532／2200 字 · 約 1 頁」。
   字數上限沿用 autobiography_service.paragraph_budgets（依簡章比重分配）；頁數以一頁約 700 字估。 */
(function () {
  "use strict";
  var page = document.querySelector("[data-f5]");
  if (!page || !F5 || !F5.paragraphs) return;
  var totals = page.querySelectorAll("[data-f5-total]");   // 上方一列＋「這章需要什麼」面板（手機看這裡）
  var perPage = F5.chars_per_page || 700;
  var counters = [];
  function length(text) { return (text || "").replace(/\s/g, "").length; }
  page.querySelectorAll("textarea.pv-inline-text").forEach(function (field) {
    var paragraph = field.nextElementSibling;
    if (!paragraph || !paragraph.matches("[data-inline-paragraph]")) return;
    var info = F5.paragraphs[paragraph.dataset.inlineParagraph] || {};
    var budget = info.budget || 250;
    var box = paragraph.nextElementSibling && paragraph.nextElementSibling.matches(".f5-marks") ? paragraph.nextElementSibling : null;
    if (!box) { box = document.createElement("div"); box.className = "f5-marks"; paragraph.after(box); }
    var counter = document.createElement("span");
    counter.className = "f5-count";
    box.insertBefore(counter, box.firstChild);
    counters.push({field: field, counter: counter, budget: budget});
  });
  function refresh() {
    var sum = 0;
    counters.forEach(function (c) {
      var n = length(c.field.value);
      sum += n;
      c.counter.textContent = n + "／" + c.budget + " 字";
      c.counter.classList.toggle("is-over", n > c.budget);
      c.counter.title = n > c.budget ? "超過建議字數 " + (n - c.budget) + " 字，審查老師比較沒耐心看長段落" : "建議字數 " + c.budget + " 字以內";
    });
    var pages = Math.max(1, Math.ceil(sum / perPage));
    totals.forEach(function (total) {
      total.textContent = sum + "／" + (F5.total_budget || 2200) + " 字 · 約 " + pages + " 頁";
      total.classList.toggle("is-over", sum > (F5.total_budget || 2200));
    });
  }
  page.addEventListener("input", function (event) {
    if (event.target.matches && event.target.matches("textarea.pv-inline-text")) refresh();
  });
  refresh();
})();

/* 融合 5 第 8 項：導師建議像追蹤修訂（紅色刪除線＝建議拿掉、綠底＝建議換成），每處「接受／不接受」沿用既有流程；
   「和導師看過的版本比較」：在每段下方攤開和送審那一版的差異（綠底＝新加、紅色刪除線＝拿掉）。 */
(function () {
  "use strict";
  var page = document.querySelector("[data-f5]");
  if (!page || !F5 || !F5.paragraphs) return;
  var csrf = (document.querySelector("input[name='csrf_token']") || {}).value || "";
  function marksFor(paragraph) {
    var box = paragraph.nextElementSibling && paragraph.nextElementSibling.matches(".f5-marks") ? paragraph.nextElementSibling : null;
    if (!box) { box = document.createElement("div"); box.className = "f5-marks"; paragraph.after(box); }
    return box;
  }
  function form(action, label, kind) {
    var f = document.createElement("form");
    f.method = "post";
    f.action = action;
    var token = document.createElement("input");
    token.type = "hidden"; token.name = "csrf_token"; token.value = csrf;
    var button = document.createElement("button");
    button.type = "submit";
    button.className = "f5-track__btn f5-track__btn--" + kind;
    button.textContent = label;
    f.appendChild(token); f.appendChild(button);
    return f;
  }
  page.querySelectorAll("[data-inline-paragraph]").forEach(function (paragraph) {
    var info = F5.paragraphs[paragraph.dataset.inlineParagraph];
    if (!info || !info.suggestions || !info.suggestions.length) return;
    var box = marksFor(paragraph);
    info.suggestions.forEach(function (item) {
      var block = document.createElement("div");
      block.className = "f5-track";
      var text = document.createElement("p");
      text.className = "f5-track__text";
      var del = document.createElement("del");
      del.textContent = item.original;
      var ins = document.createElement("ins");
      ins.textContent = item.replacement;
      text.appendChild(del); text.appendChild(ins);
      var bar = document.createElement("div");
      bar.className = "f5-track__bar";
      var who = document.createElement("span");
      who.textContent = item.author + "的建議修改";
      bar.appendChild(who);
      bar.appendChild(form(item.accept, "接受", "yes"));
      bar.appendChild(form(item.reject, "不接受", "no"));
      block.appendChild(text); block.appendChild(bar);
      box.insertBefore(block, box.firstChild);
    });
  });

  var compare = page.querySelector("[data-f5-compare]");
  var seen = F5.seen;
  if (!compare || !seen) return;
  compare.hidden = false;
  compare.textContent = "和導師看過的第 " + seen.version + " 版比較";
  compare.addEventListener("click", function () {
    var on = compare.getAttribute("aria-pressed") !== "true";
    compare.setAttribute("aria-pressed", String(on));
    page.querySelectorAll(".f5-diff").forEach(function (el) { el.remove(); });
    if (!on) return;
    var changed = 0;
    page.querySelectorAll("[data-inline-paragraph]").forEach(function (paragraph) {
      var diff = seen.paragraphs[Number(paragraph.dataset.inlineParagraph)];
      if (!diff || !diff.changed) return;
      changed += 1;
      var block = document.createElement("div");
      block.className = "f5-diff";
      block.innerHTML = "<span class=\"f5-diff__label\">和第 " + seen.version + " 版比：綠底＝新加、紅色刪除線＝拿掉</span><p></p>";
      block.querySelector("p").innerHTML = diff.html;   // 後端已跳脫，只含 <del>／<ins>
      marksFor(paragraph).insertBefore(block, marksFor(paragraph).firstChild);
    });
    var first = page.querySelector(".f5-diff");
    if (first) first.scrollIntoView({block: "center", behavior: "smooth"});
    compare.textContent = changed ? "收起比較（" + changed + " 段有改）" : "和第 " + seen.version + " 版一樣，沒有改";
  });
})();

/* 融合 5 驗收修正 2：上方一列空間不夠時（例如 1280 寬打開右側面板），次要的鈕依序收進「⋯ 更多」，
   工具列永遠不出現橫向捲動；空間夠了再放回原位。收的順序：預覽 → 編輯文字 → 版本紀錄 → 尋找。 */
(function () {
  "use strict";
  var page = document.querySelector("[data-f5]");
  var bar = page && page.querySelector(".f5-top");
  var more = bar && bar.querySelector("[data-f5-more]");
  if (!more) return;
  var menu = more.querySelector("[data-f5-more-menu]");
  var items = Array.prototype.slice.call(bar.querySelectorAll("[data-f5-collapse]"))
    .sort(function (a, b) { return a.dataset.f5Collapse - b.dataset.f5Collapse; })
    .map(function (el) { var spot = document.createComment("f5-more"); el.before(spot); return {el: el, spot: spot}; });
  var lasts = Array.prototype.slice.call(bar.querySelectorAll("[data-f5-last]"))
    .sort(function (a, b) { return a.dataset.f5Last - b.dataset.f5Last; })
    .map(function (el) { var spot = document.createComment("f5-last"); el.before(spot); return {el: el, spot: spot}; });
  var busy = false;
  // 12-01 使用者：手機上「上面一列、底下又一列，很佔位置」→ 只留上面一列。
  // 底下圖示軌的「需要、資料、小助手、導師」收進「⋯ 更多工具」最下面（版本、尋找上面一列本來就有）；按了等於按原本的鈕
  var phone = window.matchMedia("(max-width: 720px)");
  var railBox = document.createElement("div");
  railBox.className = "f5-more__rail";
  Array.prototype.forEach.call(page.querySelectorAll(".f5-rail [data-f5-open]:not([data-f5-open='history'])"), function (orig) {
    var proxy = document.createElement("button");
    proxy.type = "button"; proxy.setAttribute("role", "menuitem");
    proxy.className = "f5-more__rail-item";
    proxy.innerHTML = orig.querySelector("svg") ? orig.querySelector("svg").outerHTML : "";
    proxy.appendChild(document.createTextNode(orig.getAttribute("aria-label") || orig.textContent.trim()));
    proxy.addEventListener("click", function () { orig.click(); });
    railBox.appendChild(proxy);
  });
  function overflowing() { return bar.scrollWidth > bar.clientWidth + 1; }
  // 12-01 走查：「全景」是別的程式後來插進工具列的，一開始的清單抓不到 → 每次重算前補抓新出現的可收項目
  function collect() {
    Array.prototype.forEach.call(bar.querySelectorAll("[data-f5-collapse]"), function (el) {
      if (items.some(function (item) { return item.el === el; }) || el.parentNode === menu) return;
      var spot = document.createComment("f5-more"); el.before(spot); items.push({el: el, spot: spot});
    });
    items.sort(function (a, b) { return a.el.dataset.f5Collapse - b.el.dataset.f5Collapse; });
  }
  function fit() {
    if (busy) return;
    busy = true;
    var wasOpen = more.open;
    collect();
    items.forEach(function (item) { if (item.el.parentNode === menu) { item.spot.after(item.el); item.el.classList.remove("is-in-more"); } });
    lasts.forEach(function (item) { if (item.el.parentNode === menu) { item.spot.after(item.el); item.el.classList.remove("is-in-more"); } });
    TIGHT.forEach(function (name) { bar.classList.remove(name); });
    more.hidden = true;
    more.open = false;
    var withRail = phone.matches && railBox.children.length;
    if (withRail) { more.hidden = false; menu.appendChild(railBox); } else if (railBox.parentNode) railBox.remove();
    for (var i = 0; i < items.length && overflowing(); i++) {
      if (more.hidden) more.hidden = false;
      menu.insertBefore(items[i].el, withRail ? railBox : null);
      items[i].el.classList.add("is-in-more");
    }
    if (!menu.children.length) more.hidden = true;
    // W05：收完還是擠（平板、1280 打開側欄）就再一步步縮：藏版本字數 → 藏圖示旁的字 → 校系名稱變短 → 存檔、送導師用短字；
    // 「存成新版本」「送給導師」永遠留在工具列上，不會被擠出畫面
    for (var t = 0; t < TIGHT.length && overflowing(); t++) bar.classList.add(TIGHT[t]);
    // 12-22：很窄的手機（約 345px 以下）全部縮完還放不下 → 最後才把「復原」「目錄」收進「⋯」；「儲存」「送出」「退出」永遠留在列上
    for (var k = 0; k < lasts.length && overflowing(); k++) {
      more.hidden = false;
      menu.insertBefore(lasts[k].el, withRail ? railBox : null);
      lasts[k].el.classList.add("is-in-more");
    }
    // 「⋯」很靠左時（窄手機），選單改成從按鈕左邊往右開，不然會超出畫面左邊
    more.classList.toggle("f5-more--open-right", !more.hidden && more.getBoundingClientRect().right < 200);
    // 12-29：這裡搬動按鈕也會被下面的監看器記到，不清掉就會每一格畫面重排一次，「⋯」一打開就被關掉
    watcher.takeRecords();
    more.open = wasOpen && !more.hidden;  // 重排不關掉使用者正在看的選單
    busy = false;
  }
  // 12-22：手機 375px 縮到 short-btn 還超出 26px，「退出」被切掉 → 再加最後一步，把間距和按鈕左右留白收到最小（按鈕仍 44px 高）
  var TIGHT = ["f5-top--no-status", "f5-top--no-label", "f5-top--short-school", "f5-top--short-btn", "f5-top--tightest", "f5-top--narrow-icons"];   // narrow-icons：360px 寬才會用到，圖示鈕寬 44 → 40（高仍 44）
  // 「全景」鈕等是別的程式後來插進工具列的：工具列內容變了也要重算
  var watcher = new MutationObserver(function () { if (!busy) requestAnimationFrame(fit); });
  // 「段落工具」是後來才拿掉 hidden、版本文字也會變長，所以連裡面的增減與顯示隱藏都要看
  watcher.observe(bar, {childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["hidden"]});
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(fit);  // 字型載入後字寬會變
  if (typeof ResizeObserver === "function") new ResizeObserver(function () { requestAnimationFrame(fit); }).observe(bar);
  window.addEventListener("resize", fit);
  if (phone.addEventListener) phone.addEventListener("change", fit);
  menu.addEventListener("click", function () { more.open = false; });
  document.addEventListener("click", function (event) { if (more.open && !more.contains(event.target)) more.open = false; });
  fit();
})();

/* 融合 5 驗收修正 5：找不到根據的句子直接在紙上原文畫橘色虛線底線，不再在段落下方重寫一次。
   文字框沒辦法只替幾個字加樣式，所以在框底下墊一層字型、行距、換行都相同的底圖畫線；
   游標停在那句時，下方出現「找不到根據」說明和「@ 插入資料」。列印與 Word 都不含這些標記。 */
(function () {
  "use strict";
  var page = document.querySelector("[data-f5]");
  if (!page || !F5 || !F5.paragraphs) return;
  var COPY = ["fontFamily", "fontSize", "fontWeight", "lineHeight", "letterSpacing", "textIndent", "textAlign",
              "paddingTop", "paddingRight", "paddingBottom", "paddingLeft", "wordBreak", "overflowWrap"];
  function esc(text) { return text.replace(/[&<>]/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;"}[c]; }); }
  page.querySelectorAll("[data-inline-paragraph]").forEach(function (paragraph) {
    var info = F5.paragraphs[paragraph.dataset.inlineParagraph];
    var field = paragraph.previousElementSibling;
    if (!info || !info.unsupported || !info.unsupported.length) return;
    if (!field || !field.matches("textarea.pv-inline-text")) return;
    var wrap = document.createElement("div");
    wrap.className = "f5-hl";
    field.before(wrap);
    var back = document.createElement("div");
    back.className = "f5-hl__back";
    back.setAttribute("aria-hidden", "true");
    wrap.appendChild(back);
    wrap.appendChild(field);
    var style = getComputedStyle(field);
    COPY.forEach(function (key) { back.style[key] = style[key]; });
    var tip = document.createElement("div");
    tip.className = "f5-hl__tip";
    tip.setAttribute("role", "note");
    tip.hidden = true;
    tip.innerHTML = "<b>找不到根據</b><span>在你已確認的資料裡找不到這件事：補一筆資料，或改寫成你真的做過、有根據的句子。</span>";
    var at = document.createElement("button");
    at.type = "button";
    at.className = "f5-at-btn";
    at.textContent = "@ 插入資料";
    tip.appendChild(at);
    wrap.after(tip);
    at.addEventListener("click", function () {
      var marks = paragraph.nextElementSibling && paragraph.nextElementSibling.matches(".f5-marks") ? paragraph.nextElementSibling : null;
      var real = marks && marks.querySelector(".f5-at-btn");
      if (real) real.click();
    });
    function ranges() {
      var list = [];
      info.unsupported.forEach(function (sentence) {
        var from = field.value.indexOf(sentence);
        if (from >= 0) list.push([from, from + sentence.length]);
      });
      return list.sort(function (a, b) { return a[0] - b[0]; });
    }
    function paint() {
      var text = field.value, html = "", pos = 0;
      ranges().forEach(function (r) {
        if (r[0] < pos) return;
        html += esc(text.slice(pos, r[0])) + "<mark class=\"f5-hl__mark\">" + esc(text.slice(r[0], r[1])) + "</mark>";
        pos = r[1];
      });
      back.innerHTML = html + esc(text.slice(pos)) + "\n";
      wrap.classList.toggle("has-marks", pos > 0);
    }
    function caretCheck() {
      var caret = field.selectionStart;
      tip.hidden = !ranges().some(function (r) { return caret >= r[0] && caret <= r[1]; });
    }
    field.addEventListener("input", function () { paint(); caretCheck(); });
    field.addEventListener("click", caretCheck);
    field.addEventListener("keyup", caretCheck);
    field.addEventListener("blur", function () { setTimeout(function () { if (!tip.contains(document.activeElement)) tip.hidden = true; }, 150); });
    paint();
  });
})();

/* 融合 5 驗收修正 6：左側目錄標出「目前看到的章」，跟著紙張捲動位置走；點目錄跳頁後也馬上標對。
   判斷方式：紙區上緣往下三分之一的位置落在哪一章（每章從它的標題那張紙開始，到下一章開始前為止）。 */
(function () {
  "use strict";
  var page = document.querySelector("[data-f5]");
  var stage = page && page.querySelector("[data-a4-stage]");
  var links = page ? Array.prototype.slice.call(page.querySelectorAll("#bio-outline a[href^='#']")) : [];
  if (!stage || !links.length) return;
  var targets = links.map(function (link) {
    return {link: link, el: page.querySelector(link.getAttribute("href"))};
  }).filter(function (t) { return t.el; });
  var current = null;
  function mark(link) {
    if (link === current) return;
    if (current) { current.classList.remove("is-current"); current.removeAttribute("aria-current"); }
    current = link;
    if (link) {
      link.classList.add("is-current");
      link.setAttribute("aria-current", "location");
      var box = link.closest(".bio-document-outline");
      if (box) {
        var l = link.getBoundingClientRect(), b = box.getBoundingClientRect();
        if (l.top < b.top || l.bottom > b.bottom) box.scrollTop += l.top - b.top - b.height / 3;
      }
    }
    page.dispatchEvent(new CustomEvent("bio:active-paper", { detail: link?.getAttribute("href") }));
  }
  function update() {
    var view = stage.getBoundingClientRect();
    // 整頁捲動時用畫面的三分之一處；「全景」時用紙張區的三分之一處
    var line = stage.scrollHeight > stage.clientHeight + 2 ? view.top + view.height / 3 : innerHeight / 3;
    var found = null;
    targets.forEach(function (t) { if (t.el.getBoundingClientRect().top <= line) found = t.link; });
    mark(found);
  }
  var ticking = false;
  function onScroll() {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(function () { ticking = false; update(); });
  }
  stage.addEventListener("scroll", onScroll, {passive: true});
  window.addEventListener("scroll", onScroll, {passive: true});
  links.forEach(function (link) {
    link.addEventListener("click", function () {
      mark(link);
      setTimeout(update, 700);   // 平滑捲動結束後再依實際位置確認一次
    });
  });
  window.addEventListener("resize", update);
  update();
})();
