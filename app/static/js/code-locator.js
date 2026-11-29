// 顯示程式位置（2026-11-29，只有系統管理員會載入）：開關、點路徑複製。開關狀態只存在這台瀏覽器。
(function () {
  var root = document.querySelector("[data-code-loc]");
  if (!root) return;
  var panel = root.querySelector("[data-code-loc-panel]");
  var toggle = root.querySelector(".code-loc__toggle");
  var status = root.querySelector("[data-code-loc-status]");
  var KEY = "code-locator";

  function setOpen(open) {
    panel.hidden = !open;
    toggle.setAttribute("aria-pressed", open ? "true" : "false");
    document.documentElement.classList.toggle("code-loc-on", open);
    try { localStorage.setItem(KEY, open ? "on" : "off"); } catch (e) {}
  }

  root.querySelectorAll("[data-code-loc-toggle]").forEach(function (button) {
    button.addEventListener("click", function () { setOpen(panel.hidden); });
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && !panel.hidden) { setOpen(false); toggle.focus(); }
  });

  function fallbackCopy(text) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    var ok = false;
    try { ok = document.execCommand("copy"); } catch (e) {}
    area.remove();
    return ok;
  }

  root.querySelectorAll("[data-code-loc-copy]").forEach(function (button) {
    button.addEventListener("click", function () {
      var text = button.getAttribute("data-code-loc-copy");
      function done(ok) {
        status.textContent = ok ? "已複製：" + text : "瀏覽器不允許自動複製，已選取路徑，請按 Ctrl+C：";
        if (!ok) {
          var pathText = document.createElement("span");
          pathText.textContent = text;
          status.appendChild(pathText);
          var range = document.createRange();
          range.selectNodeContents(pathText);
          var selection = window.getSelection();
          selection.removeAllRanges();
          selection.addRange(range);
        } else {
          button.classList.add("is-copied");
          setTimeout(function () { button.classList.remove("is-copied"); }, 1200);
        }
      }
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(fallbackCopy(text)); });
      } else {
        done(fallbackCopy(text));
      }
    });
  });

  var saved = null;
  try { saved = localStorage.getItem(KEY); } catch (e) {}
  if (saved === "on") setOpen(true);
})();
