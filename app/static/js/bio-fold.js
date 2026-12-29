/* W05（2026-11-30）自傳頁整頁捲動的配套（樣式在 css/autobiography-scroll.css）：
   1. 量工具列高度，讓目錄、面板、尋找框黏在工具列正下方。
   2. 手機（≤720px）：校系名稱移到工具列上方，工具列只排一列。
   3. 手機：A4 章節用標題收合，預設只展開正在寫的那章；點標題展開（同時收起別章）。
      內容只是裁切藏起來，「跳到【請補】」「尋找」「先去補」點進文字欄時會自動展開那一章。
      電腦、平板全部展開，不收合。 */
(function () {
  "use strict";
  var panel = document.getElementById("bio-a4-panel");
  var page = panel && panel.querySelector("[data-f5]");
  if (!page) return;
  var bar = page.querySelector(".f5-top");
  var stage = page.querySelector("[data-a4-stage]");
  var pagesBox = stage && stage.querySelector(".pv-pages");
  var phone = matchMedia("(max-width: 720px)");

  function remember(key, value) { try { localStorage.setItem(key, value); } catch (e) { /* 私密視窗 */ } }
  function recall(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }
  function refit() { if (stage) stage.dispatchEvent(new Event("a4:refit")); }

  // 1. 工具列高度
  if (bar && "ResizeObserver" in window) {
    new ResizeObserver(function () {
      if (bar.offsetHeight) panel.style.setProperty("--bio-bar-h", bar.offsetHeight + "px");
    }).observe(bar);
  }

  // 2. 手機：校系名稱（可切換校系）移到工具列上方
  var school = bar && bar.querySelector(".f5-school");
  var schoolHome = school && school.nextSibling;
  var schoolRow = document.createElement("div");
  schoolRow.className = "f5-school-row";
  function placeSchool() {
    if (!school) return;
    if (phone.matches) {
      if (!schoolRow.parentNode) bar.before(schoolRow);
      schoolRow.appendChild(school);
    } else if (school.parentNode !== bar) {
      bar.insertBefore(school, schoolHome);
      schoolRow.remove();
    }
  }
  placeSchool();

  // 3. 手機章節收合——12-02 使用者：「不要一層又包一層，現場報告很趕，一個一個點開太浪費時間」→ 關掉，手機也全部展開。
  //    收合的程式留著不刪（FOLD 改成 true 就會恢復），章節標題按鈕在不收合時本來就不顯示。
  var FOLD = false;
  var folding = {get matches() { return FOLD && phone.matches; }};
  if (!pagesBox) { phone.addEventListener("change", placeSchool); return; }
  var draft = bar && bar.dataset.draftId || "";
  var KEY = "bio-fold-open:" + draft;
  var MARK = "【請補";
  var groups = [];   // {head, start, papers: [...], name}

  function nameOf(paper) {
    if (paper.classList.contains("pv-cover")) return "封面";
    var title = paper.querySelector(":scope > .pv-paper__title");
    return title ? title.textContent.replace(/\s+/g, " ").trim() : "";
  }
  function build() {
    var list = Array.prototype.slice.call(pagesBox.querySelectorAll(":scope > .pv-paper"));
    var current = null;
    list.forEach(function (paper) {
      var name = nameOf(paper);
      if (name || !current) {
        current = {start: paper, papers: [paper], name: name || "（未命名）"};
        groups.push(current);
      } else {
        current.papers.push(paper);
      }
    });
    groups.forEach(function (group, i) {
      var head = document.createElement("button");
      head.type = "button";
      head.className = "pv-fold-head";
      head.dataset.foldGroup = String(i);
      head.innerHTML = "<span class=\"pv-fold-head__name\"></span><span class=\"pv-fold-head__note\"></span><span class=\"pv-fold-head__icon\" aria-hidden=\"true\">⌄</span>";
      head.querySelector(".pv-fold-head__name").textContent = group.name;
      group.start.classList.add("pv-fold-start");
      group.start.insertBefore(head, group.start.firstChild);
      group.head = head;
      head.addEventListener("click", function () {
        var open = head.getAttribute("aria-expanded") !== "true";
        openOnly(open ? group : null);
        if (open) {
          remember(KEY, group.start.id || String(i));
          group.start.scrollIntoView({block: "start"});   // 停在工具列下面（scroll-margin-top）
        }
      });
    });
  }
  function blanksIn(group) {
    var n = 0;
    group.papers.forEach(function (paper) {
      paper.querySelectorAll("textarea.pv-inline-text").forEach(function (field) {
        n += field.value.split(MARK).length - 1;
      });
    });
    return n;
  }
  function note(group) {
    var n = blanksIn(group);
    var el = group.head.querySelector(".pv-fold-head__note");
    el.textContent = n ? "【請補】" + n : "";
    group.head.setAttribute("aria-label", group.name + (n ? "，還有 " + n + " 處【請補】" : "")
      + (group.head.getAttribute("aria-expanded") === "true" ? "（點一下收起）" : "（點一下展開）"));
  }
  function setOpen(group, open) {
    var on = folding.matches;
    group.head.setAttribute("aria-expanded", String(open || !on));
    group.start.classList.toggle("is-folded", on && !open);
    group.papers.slice(1).forEach(function (paper) { paper.classList.toggle("is-fold-rest", on && !open); });
    if (on && open) {
      var style = getComputedStyle(group.start);
      group.start.style.setProperty("--fold-pad", style.paddingTop);
      group.start.style.setProperty("--fold-pad-x", style.paddingLeft);
    }
    if (!open) group.start.scrollTop = 0;
    note(group);
  }
  function openOnly(target) {
    groups.forEach(function (group) { setOpen(group, group === target); });
    refit();
  }
  function groupOf(el) {
    var paper = el && el.closest && el.closest(".pv-pages > .pv-paper");
    if (!paper) return null;
    return groups.find(function (g) { return g.papers.indexOf(paper) >= 0; }) || null;
  }
  // 「正在寫的那章」：網址 #章節 → 上次打開的章 → 第一個還有【請補】的章 → 自傳章 → 第一個章節
  function pickActive() {
    var byId = function (id) { var el = id && document.getElementById(id); return el ? groupOf(el) : null; };
    var hash = location.hash ? decodeURIComponent(location.hash.slice(1)) : "";
    var saved = recall(KEY);
    return byId(hash)
      || byId(saved) || (saved && /^\d+$/.test(saved) ? groups[Number(saved)] : null)
      || groups.find(function (g) { return blanksIn(g) > 0; })
      || groups.find(function (g) { return g.start.classList.contains("pv-writing"); })
      || groups.find(function (g) { return g.start.classList.contains("pv-chapter"); })
      || groups[0];
  }
  function apply() {
    page.classList.toggle("f5-fold", folding.matches);
    var active = folding.matches ? pickActive() : null;
    groups.forEach(function (group) { setOpen(group, !folding.matches || group === active); });
    refit();
  }
  function reveal(el) {
    var group = groupOf(el);
    if (!group || !folding.matches || !group.start.classList.contains("is-folded") && !group.papers.some(function (p) { return p.classList.contains("is-fold-rest"); })) return false;
    openOnly(group);
    remember(KEY, group.start.id || String(groups.indexOf(group)));
    return true;
  }
  // 給其他程式（尋找）用：跳到某個元素前先展開它所在的章
  window.bioFold = {reveal: reveal};

  build();
  apply();

  // 12-02 使用者：「點左邊的選單就直接到主要的地方，不要往下捲」——電腦版原本停在封面，自傳在第 11 頁，
  // 要捲 10 頁才到。打開頁面直接停在自傳那章（工具列下面）；要看封面點左邊目錄。
  // 網址有 #章節、頁面上有提示訊息（已儲存、已送出、錯誤）或「上次讀到的位置」被瀏覽器還原時不跳，免得錯過訊息。
  function landOnWriting() {
    if (location.hash || window.scrollY > 40) return;   // 手機也全部展開了，一樣直接停在自傳
    var params = new URLSearchParams(location.search);
    params.delete("program_id");
    if (String(params) || document.querySelector("main [role=alert]:not([hidden]), main .notice[role=status]:not([hidden])")) return;
    var writing = groups.find(function (g) { return g.start.classList.contains("pv-writing"); });
    if (writing) writing.start.scrollIntoView({block: "start", behavior: "instant"});
  }
  if (document.readyState === "complete") landOnWriting(); else window.addEventListener("load", landOnWriting, {once: true});
  phone.addEventListener("change", function () { placeSchool(); apply(); });

  // 點進收起的章裡的文字欄（跳到【請補】、先去補、Tab 鍵）→ 展開那一章，並把文字欄捲到畫面中間
  pagesBox.addEventListener("focusin", function (event) {
    var field = event.target;
    if (field.classList.contains("pv-fold-head")) return;
    if (reveal(field)) setTimeout(function () { field.scrollIntoView({block: "center"}); }, 0);
  });
  // 目錄（左側、紙上目錄頁）的連結：先展開目標章，再照原本的方式跳過去
  document.addEventListener("click", function (event) {
    var link = event.target.closest && event.target.closest("a[href^='#']");
    if (!link || !folding.matches) return;
    var target = document.getElementById(decodeURIComponent(link.getAttribute("href").slice(1)));
    if (target && pagesBox.contains(target)) reveal(target);
  }, true);
  window.addEventListener("hashchange", function () {
    var target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
    if (target && reveal(target)) target.scrollIntoView({block: "start"});
  });
  // 打字時更新標題列上的【請補】數
  pagesBox.addEventListener("input", function (event) {
    var group = groupOf(event.target);
    if (group) note(group);
  });
})();
