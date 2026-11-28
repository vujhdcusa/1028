/* 11-29 鉛筆功能：調整選單排列視窗。
   個人選單的「調整選單排列」打開；拖曳 ⋮⋮ 把手、上下箭頭鈕、或把手上按鍵盤上下鍵都能排。
   儲存時把排法送到 /nav-prefs（JSON，權杖放 X-CSRFToken），成功就重新整理讓側欄、底部列換成新排法。 */
(function () {
  "use strict";
  var dlg = document.getElementById("nav-edit");
  if (!dlg) return;
  var msg = dlg.querySelector("[data-nav-edit-msg]");

  function say(text, bad) {
    msg.textContent = text || "";
    msg.classList.toggle("is-bad", !!bad);
  }

  document.addEventListener("click", function (e) {
    if (e.target.closest("[data-nav-edit-open]")) {
      e.preventDefault();
      if (document.documentElement.hasAttribute("data-nav-changed")) {
        // 剛在側欄上拖過，視窗裡的順序是舊的：重新整理後自動打開
        location.hash = "nav-edit";
        location.reload();
        return;
      }
      // 手機抽屜開著就先關掉
      if (document.documentElement.hasAttribute("data-sidebar-open")) {
        var closeBtn = document.querySelector("[data-sidebar-close]");
        if (closeBtn) closeBtn.click();
      }
      // 先收起個人選單（面板是 [hidden] 切換的）
      var panel = e.target.closest(".account-menu__panel");
      if (panel) {
        panel.hidden = true;
        var btn = document.querySelector("[data-menu-toggle]");
        if (btn) btn.setAttribute("aria-expanded", "false");
      }
      say("");
      if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
    }
  });
  if (location.hash === "#nav-edit") {
    history.replaceState(null, "", location.pathname + location.search);
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
  }
  dlg.addEventListener("click", function (e) {
    if (e.target === dlg || e.target.closest("[data-nav-edit-close]")) dlg.close();
  });

  // 三個分頁
  var tabs = dlg.querySelectorAll("[data-nav-edit-tab]");
  tabs.forEach(function (tab) {
    tab.addEventListener("click", function () {
      tabs.forEach(function (t) { t.setAttribute("aria-selected", t === tab ? "true" : "false"); });
      dlg.querySelectorAll("[data-nav-edit-panel]").forEach(function (p) {
        p.hidden = p.getAttribute("data-nav-edit-panel") !== tab.getAttribute("data-nav-edit-tab");
      });
    });
  });

  // 移動：同一層的兄弟之間換位置
  function move(li, step) {
    var sib = step < 0 ? li.previousElementSibling : li.nextElementSibling;
    if (!sib) return;
    if (step < 0) li.parentNode.insertBefore(li, sib); else li.parentNode.insertBefore(sib, li);
    li.classList.remove("is-moved"); void li.offsetWidth; li.classList.add("is-moved");
  }
  function ownLi(el) { return el.closest(".nav-edit__group, .nav-edit__item"); }

  dlg.addEventListener("click", function (e) {
    var b = e.target.closest("[data-move]");
    if (!b) return;
    move(ownLi(b), parseInt(b.getAttribute("data-move"), 10));
    b.focus();
  });
  dlg.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && e.target.matches("[data-label-input]")) {
      e.preventDefault();
      dlg.querySelector("[data-nav-edit-save]").click();
      return;
    }
    var grip = e.target.closest("[data-grip]");
    if (!grip || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
    e.preventDefault();
    move(ownLi(grip), e.key === "ArrowUp" ? -1 : 1);
    grip.focus();
  });

  // 拖曳（滑鼠、觸控都用指標事件）：只在同一層清單裡換位置
  var drag = null;
  dlg.addEventListener("pointerdown", function (e) {
    var grip = e.target.closest("[data-grip]");
    if (!grip || e.button > 0) return;
    var li = ownLi(grip);
    drag = { li: li, list: li.parentNode, id: e.pointerId };
    li.classList.add("is-dragging");
    grip.setPointerCapture(e.pointerId);
    e.preventDefault();
  });
  dlg.addEventListener("pointermove", function (e) {
    if (!drag || e.pointerId !== drag.id) return;
    // 拖到清單上下邊緣時自動捲動（長清單從最下面拖到最上面）
    var pane = drag.li.closest(".nav-edit__panel");
    if (pane) {
      var pr = pane.getBoundingClientRect();
      if (e.clientY < pr.top + 36) pane.scrollTop -= 14;
      else if (e.clientY > pr.bottom - 36) pane.scrollTop += 14;
    }
    var kids = Array.prototype.filter.call(drag.list.children, function (c) { return c !== drag.li; });
    for (var i = 0; i < kids.length; i++) {
      var r = kids[i].getBoundingClientRect();
      if (e.clientY < r.top + r.height / 2) {
        if (drag.li.nextElementSibling !== kids[i]) drag.list.insertBefore(drag.li, kids[i]);
        return;
      }
    }
    if (drag.list.lastElementChild !== drag.li) drag.list.appendChild(drag.li);
  });
  function endDrag() {
    if (!drag) return;
    drag.li.classList.remove("is-dragging");
    drag = null;
  }
  dlg.addEventListener("pointerup", endDrag);
  dlg.addEventListener("pointercancel", endDrag);

  // 底部列一定要剛好 4 個
  var countEl = dlg.querySelector("[data-tab-count]");
  function tabCount() {
    var n = dlg.querySelectorAll("[data-tab-on]:checked").length;
    if (countEl) {
      countEl.textContent = n;
      countEl.classList.toggle("is-bad", n !== 4);
    }
    return n;
  }
  dlg.addEventListener("change", function (e) { if (e.target.matches("[data-tab-on]")) tabCount(); });
  tabCount();

  function collect() {
    var data = { sidebar_groups: [], sidebar_items: {}, sidebar_hidden: [], tabs: [], bubbles: [], sidebar_labels: {} };
    dlg.querySelectorAll("[data-label-input]").forEach(function (inp) {
      var v = inp.value.replace(/\s+/g, " ").trim();
      if (v && v !== inp.getAttribute("data-label-default")) data.sidebar_labels[inp.getAttribute("data-label-key")] = v;
    });
    dlg.querySelectorAll('[data-sort="groups"] > .nav-edit__group').forEach(function (g) {
      var name = g.getAttribute("data-name");
      data.sidebar_groups.push(name);
      var hrefs = [];
      g.querySelectorAll("[data-href]").forEach(function (it) {
        var href = it.getAttribute("data-href");
        hrefs.push(href);
        var box = it.querySelector("[data-shown]");
        if (box && !box.checked && !box.disabled) data.sidebar_hidden.push(href);
      });
      data.sidebar_items[name] = hrefs;
    });
    dlg.querySelectorAll('[data-sort="tabs"] > [data-key]').forEach(function (t) {
      if (t.querySelector("[data-tab-on]").checked) data.tabs.push(t.getAttribute("data-key"));
    });
    dlg.querySelectorAll('[data-sort="bubbles"] > [data-label]').forEach(function (b) {
      data.bubbles.push(b.getAttribute("data-label"));
    });
    return data;
  }

  function send(body, okText) {
    say("儲存中…");
    return fetch(dlg.getAttribute("data-url"), {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": dlg.getAttribute("data-csrf") },
      body: JSON.stringify(body)
    }).then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (res) {
        if (!res.ok || !res.j.ok) throw new Error((res.j && res.j.error) || "儲存失敗");
        say(okText);
        setTimeout(function () { location.reload(); }, 450);
      })
      .catch(function (err) { say(err.message || "儲存失敗，請再試一次", true); });
  }

  dlg.querySelector("[data-nav-edit-save]").addEventListener("click", function () {
    if (dlg.querySelector('[data-sort="tabs"]') && tabCount() !== 4) {
      say("手機底部列要剛好勾 4 個。", true);
      dlg.querySelector('[data-nav-edit-tab="bar"]').click();
      return;
    }
    send({ data: collect() }, "已儲存，馬上換成新的排列。");
  });
  dlg.querySelector("[data-nav-edit-reset]").addEventListener("click", function () {
    if (!window.confirm("要把側欄、底部列、泡泡都恢復成預設排列嗎？")) return;
    send({ action: "reset" }, "已恢復預設。");
  });
})();
