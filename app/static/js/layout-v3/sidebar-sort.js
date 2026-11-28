/* 11-29 使用者：「直接滑鼠放上去，長按移動位置」——側欄上長按就能拖曳排序，放開自動存（和鉛筆視窗存同一份排法）。
   - 長按項目：在同一個大類裡上下移動；長按大類標題或單一連結（首頁、畢業門檻）：整個大類一起移動。
   - 使用者：「要多一個儲存功能」——拖完不自動存，側欄底下出現「儲存／取消」；取消就回到原本順序。
     還沒儲存就點側欄的連結會先問要不要放棄。
   - 按住不到 0.45 秒、或按住時手指／滑鼠先移動了（在捲動），就當作一般點擊或捲動，不會進入拖曳。
   - 拖曳後的那一下點擊不會換頁、不會收合大類。 */
(function () {
  "use strict";
  var nav = document.querySelector("[data-nav-sort]");
  if (!nav) return;
  var HOLD = 450, SLOP = 8;
  var press = null, drag = null, swallowClick = false, snapshot = null;
  var bar = document.querySelector("[data-sort-bar]");

  function target(el) {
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
    if (bar) bar.hidden = false;
    setTimeout(function () { swallowClick = false; }, 400);
  }
  nav.addEventListener("pointerup", finish);
  nav.addEventListener("pointercancel", finish);

  // 拖完的那一下點擊不換頁、不收合；長按不要跳出瀏覽器選單、不要拖出連結
  nav.addEventListener("click", function (e) {
    if (!swallowClick && snapshot && e.target.closest("a[href]") &&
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
    if (!snapshot) return;
    snapshot.forEach(function (s) {
      nav.appendChild(s.g);
      s.lis.forEach(function (li) { s.ul.appendChild(li); });
    });
    done();
  }
  function done() {
    snapshot = null;
    if (bar) bar.hidden = true;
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
        toast("已儲存新的排列");
      })
      .catch(function () { toast("沒有存到，請再試一次", true); });
  }
})();
