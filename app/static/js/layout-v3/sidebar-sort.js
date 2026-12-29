/* 11-29 使用者：「直接滑鼠放上去，長按移動位置」——側欄上長按就能拖曳排序，放開自動存（和鉛筆視窗存同一份排法）。
   - 長按項目：在同一個大類裡上下移動；長按大類標題或單一連結（首頁、畢業門檻）：整個大類一起移動。
   - 使用者：「要多一個儲存功能」——拖完不自動存，側欄底下出現「儲存／取消」；取消就回到原本順序。
     還沒儲存就點側欄的連結會先問要不要放棄。
   - 按住不到 0.45 秒、或按住時手指／滑鼠先移動了（在捲動），就當作一般點擊或捲動，不會進入拖曳。
   - 拖曳後的那一下點擊不會換頁、不會收合大類。
   - 11-29 使用者：滑過名稱出現小鉛筆、點了就能改名（例如「我要升學！」改成「目標校系」）；按 Enter 直接儲存，
     或改完點別處、再按側欄底下的「儲存」；Esc 放棄這次改名；清空就恢復原本的名稱。全體使用者都能用。 */
(function () {
  "use strict";
  var nav = document.querySelector("[data-nav-sort]");
  if (!nav) return;
  var HOLD = 450, SLOP = 8;
  var press = null, drag = null, swallowClick = false, snapshot = null;
  var pending = {}, originals = {};  // 改過還沒存的名稱、改之前畫面上的名稱（取消時放回去）
  function dirty() { return !!snapshot || Object.keys(pending).length > 0; }
  var bar = document.querySelector("[data-sort-bar]");

  function target(el) {
    if (el.closest("[data-rename-for], .sidebar__rename")) return null;
    var li = el.closest(".sidebar__items > li");
    if (li) return li;
    if (el.closest(".sidebar__group-title, .sidebar__link--solo")) return el.closest(".sidebar__group");
    return null;
  }

  function cancelPress() {
    if (!press) return;
    clearTimeout(press.timer);
    press.el.classList.remove("is-pressing");
    press = null;
  }

  nav.addEventListener("pointerdown", function (e) {
    if (e.button > 0 || drag) return;
    var el = target(e.target);
    if (!el) return;
    press = { el: el, x: e.clientX, y: e.clientY, id: e.pointerId };
    el.classList.add("is-pressing");
    press.timer = setTimeout(function () {
      if (!press) return;
      if (!snapshot) snapshot = takeSnapshot();
      drag = { el: press.el, list: press.el.parentNode, id: press.id };
      press = null;
      drag.el.classList.remove("is-pressing");
      drag.el.classList.add("is-dragging");
      nav.classList.add("is-sorting");
      swallowClick = true;
      try { nav.setPointerCapture(drag.id); } catch (err) { /* 抓不到就算了 */ }
      if (navigator.vibrate) navigator.vibrate(12);
    }, HOLD);
  });

  nav.addEventListener("pointermove", function (e) {
    if (press && e.pointerId === press.id) {
      if (Math.abs(e.clientX - press.x) > SLOP || Math.abs(e.clientY - press.y) > SLOP) cancelPress();
      return;
    }
    if (!drag || e.pointerId !== drag.id) return;
    e.preventDefault();
    var box = nav.getBoundingClientRect();
    if (e.clientY < box.top + 40) nav.scrollTop -= 12;
    else if (e.clientY > box.bottom - 40) nav.scrollTop += 12;
    var kids = Array.prototype.filter.call(drag.list.children, function (c) { return c !== drag.el; });
    for (var i = 0; i < kids.length; i++) {
      var r = kids[i].getBoundingClientRect();
      if (e.clientY < r.top + r.height / 2) {
        if (drag.el.nextElementSibling !== kids[i]) drag.list.insertBefore(drag.el, kids[i]);
        return;
      }
    }
    if (drag.list.lastElementChild !== drag.el) drag.list.appendChild(drag.el);
  });

  function finish(e) {
    if (press && (!e || e.pointerId === press.id)) cancelPress();
    if (!drag || (e && e.pointerId !== drag.id)) return;
    drag.el.classList.remove("is-dragging");
    drag.el.classList.add("is-dropped");
    var el = drag.el;
    setTimeout(function () { el.classList.remove("is-dropped"); }, 500);
    nav.classList.remove("is-sorting");
    drag = null;
    showBar();
    setTimeout(function () { swallowClick = false; }, 400);
  }
  nav.addEventListener("pointerup", finish);
  nav.addEventListener("pointercancel", finish);

  // 拖完的那一下點擊不換頁、不收合；長按不要跳出瀏覽器選單、不要拖出連結
  nav.addEventListener("click", function (e) {
    if (!swallowClick && dirty() && e.target.closest("a[href]") &&
        !window.confirm("選單排列還沒儲存，要放棄這次的排列嗎？")) {
      e.preventDefault();
      e.stopPropagation();
      return;
    }
    if (!swallowClick) return;
    e.preventDefault();
    e.stopPropagation();
    swallowClick = false;
  }, true);
  nav.addEventListener("contextmenu", function (e) { if (press || drag) e.preventDefault(); });
  nav.addEventListener("dragstart", function (e) { e.preventDefault(); });
  nav.addEventListener("touchmove", function (e) { if (drag) e.preventDefault(); }, { passive: false });

  var prefs = {};
  try { prefs = JSON.parse(nav.getAttribute("data-prefs") || "{}") || {}; } catch (err) { prefs = {}; }

  function toast(text, bad) {
    var t = document.querySelector(".sb-sort-toast");
    if (!t) {
      t = document.createElement("div");
      t.className = "sb-sort-toast";
      t.setAttribute("role", "status");
      document.body.appendChild(t);
    }
    t.textContent = text;
    t.classList.toggle("is-bad", !!bad);
    t.classList.add("is-on");
    clearTimeout(t._h);
    t._h = setTimeout(function () { t.classList.remove("is-on"); }, 2600);
  }

  // 記下原本順序（第一次拖之前），取消時照著放回去
  function takeSnapshot() {
    return Array.prototype.map.call(nav.querySelectorAll(":scope > .sidebar__group"), function (g) {
      var ul = g.querySelector(".sidebar__items");
      return { g: g, ul: ul, lis: ul ? Array.prototype.slice.call(ul.children) : [] };
    });
  }
  function restore() {
    if (snapshot) snapshot.forEach(function (s) {
      nav.appendChild(s.g);
      s.lis.forEach(function (li) { s.ul.appendChild(li); });
    });
    Object.keys(originals).forEach(function (key) { setName(key, originals[key]); });
    done();
  }
  function done() {
    snapshot = null;
    pending = {};
    originals = {};
    if (bar) bar.hidden = true;
  }
  function showBar() {
    if (!bar) return;
    var named = Object.keys(pending).length > 0;
    bar.querySelector("[data-sort-msg]").textContent = snapshot && named ? "順序和名稱有變更" : named ? "名稱有變更" : "順序有變更";
    bar.hidden = false;
  }

  // ---- 連點兩下改名 ----
  function titleOf(key) {
    return Array.prototype.find.call(nav.querySelectorAll("[data-label-key]"), function (t) { return t.getAttribute("data-label-key") === key; });
  }
  function setName(key, text) {
    var t = titleOf(key);
    if (!t) return;
    var span = t.querySelector(".sidebar__group-name, .sidebar__text");
    var old = span ? span.textContent.trim() : "";
    if (span) span.textContent = text;
    t.title = text;
    syncPage(old, text);
  }
  // 12-01 使用者：用鉛筆改側欄名稱，這一頁的大標題、麵包屑、瀏覽器分頁標題也要馬上跟著改（不用重新整理）。
  // 伺服器端（page_band、base.html 的 <title>）本來就照改過的名稱顯示，這裡只補「當下這一頁」。
  function syncPage(old, text) {
    if (!old || old === text) return;
    document.querySelectorAll("main h1, .band h1, [aria-label='目前位置'] a, [aria-label='目前位置'] span:not([aria-hidden])").forEach(function (el) {
      // 大標題後面可能接「?」說明鈕：只換第一段文字，不動按鈕
      var node = el.firstChild;
      if (!node || node.nodeType !== 3) return;
      var v = node.textContent.trim();
      if (v === old) node.textContent = node.textContent.replace(old, text);
      // 大標題比側欄多個前綴（「主任工作台」「科辦操作紀錄」）：整個換成側欄的新名字
      else if (el.tagName === "H1" && v.length <= old.length + 4 && v.slice(-old.length) === old) node.textContent = text + " ";
    });
    var parts = document.title.split("｜");
    var head = parts[0].trim();
    if (head === old || (head.length <= old.length + 4 && head.slice(-old.length) === old)) { parts[0] = text; document.title = parts.join("｜"); }
  }
  // 一開頁就同步：目前這一項與它的大類若改過名，頁面上還寫預設名的地方換成新名字
  // （學生頁大多已由伺服器換好；畢業門檻頁、教職員與管理員頁自己寫大標題，靠這裡補）。
  (function () {
    var cur = nav.querySelector("a[aria-current='page'][data-label-key]");
    if (!cur) return;
    var pairs = [cur];
    var group = cur.closest(".sidebar__group");
    var gt = group && group.querySelector(".sidebar__group-title[data-label-key]");
    if (gt) pairs.push(gt);
    pairs.forEach(function (t) {
      var span = t.querySelector(".sidebar__group-name, .sidebar__text");
      if (span) syncPage(t.getAttribute("data-label-default"), span.textContent.trim());
    });
  })();
  // 12-02 走查第 28 項：鉛筆平常不顯示也不能用 Tab 停到；按側欄上方「整理側欄」開關才出現，再按一次收起。
  var tidy = document.querySelector("[data-nav-tidy]");
  if (tidy) tidy.addEventListener("click", function () {
    var on = !nav.classList.contains("is-tidying");
    nav.classList.toggle("is-tidying", on);
    tidy.setAttribute("aria-pressed", String(on));
    var lab = tidy.querySelector("[data-nav-tidy-label]");
    if (lab) lab.textContent = on ? "整理完成" : "整理側欄";
  });
  // 11-29 使用者：連點兩下不好發現 → 改成滑過名稱時右邊出現小鉛筆（手機一直淡淡顯示），點鉛筆改名。
  // 電腦連點兩下大類名稱仍然可以改（順手留著）。
  nav.addEventListener("click", function (e) {
    var b = e.target.closest("[data-rename-for]");
    if (!b || drag) return;
    e.preventDefault();
    e.stopPropagation();
    var t = titleOf(b.getAttribute("data-rename-for"));
    if (t) startRename(t);
  });
  nav.addEventListener("dblclick", function (e) {
    var t = e.target.closest(".sidebar__group-title");
    if (!t || drag) return;
    e.preventDefault();
    startRename(t);
  });
  function startRename(t) {
    // 大類標題、單一連結的外框是 section；一般項目的外框是 li
    var group = t.parentNode;
    if (group.querySelector(":scope > .sidebar__rename")) return;
    var key = t.getAttribute("data-label-key"), def = t.getAttribute("data-label-default");
    var span = t.querySelector(".sidebar__group-name, .sidebar__text");
    var before = span.textContent;
    var input = document.createElement("input");
    input.className = "sidebar__rename";
    input.value = before;
    input.maxLength = 20;
    input.placeholder = def;
    input.setAttribute("aria-label", "改名（原本叫「" + def + "」，按 Enter 儲存，Esc 放棄）");
    group.classList.add("is-renaming");
    // 放在名稱「前面」：收合規則是「標題後面緊接的清單」，插在中間會讓收合起來的大類露出項目
    t.before(input);
    input.focus();
    input.select();
    var finished = false;
    function close(commit, andSave) {
      if (finished) return;
      finished = true;
      var v = input.value.replace(/\s+/g, " ").trim() || def;
      input.remove();
      group.classList.remove("is-renaming");
      if (commit && v !== before) {
        if (!(key in originals)) originals[key] = before;
        pending[key] = v === def ? "" : v;
        setName(key, v);
        group.classList.add("is-dropped");
        setTimeout(function () { group.classList.remove("is-dropped"); }, 500);
      }
      if (andSave && dirty()) save();
      else if (dirty()) showBar();
      t.focus({ preventScroll: true });
    }
    input.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter") { ev.preventDefault(); close(true, true); }
      else if (ev.key === "Escape") { ev.preventDefault(); close(false, false); }
    });
    input.addEventListener("blur", function () { close(true, false); });
  }
  if (bar) {
    bar.querySelector("[data-sort-save]").addEventListener("click", save);
    bar.querySelector("[data-sort-cancel]").addEventListener("click", function () { restore(); toast("已取消，回到原本的排列"); });
  }

  function save() {
    var groups = [], items = {};
    nav.querySelectorAll(":scope > .sidebar__group").forEach(function (g) {
      var name = g.getAttribute("data-sidebar-group");
      groups.push(name);
      var links = g.querySelectorAll(".sidebar__items > li > a[href]");
      if (links.length) items[name] = Array.prototype.map.call(links, function (a) { return a.getAttribute("href"); });
    });
    var data = JSON.parse(JSON.stringify(prefs));
    data.sidebar_groups = groups;
    data.sidebar_items = Object.assign({}, data.sidebar_items || {}, items);
    var labels = Object.assign({}, data.sidebar_labels || {});
    Object.keys(pending).forEach(function (key) {
      if (pending[key]) labels[key] = pending[key]; else delete labels[key];
    });
    data.sidebar_labels = labels;
    fetch(nav.getAttribute("data-url"), {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": nav.getAttribute("data-csrf") },
      body: JSON.stringify({ data: data })
    }).then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (res) {
        if (!res.ok || !res.j.ok) throw new Error("儲存失敗");
        prefs = res.j.data || data;
        document.documentElement.setAttribute("data-nav-changed", "");
        done();
        toast("已儲存");
      })
      .catch(function () { toast("沒有存到，請再試一次", true); });
  }
})();
