/* 篩選選單連動（2026-12-02 使用者錄影回報：選了專五，班級還列一年級的班，選下去「共 0 位」）。
   用法：下一層 <select data-cascade-parent="grade">，選項 <option data-p-grade="5|4">；上層 <select name="grade">。
   上層一改：不成立的選項藏起來；目前選的值不成立就改回第一個選項（全部），並在表單內說一句為什麼。
   設計：docs/superpowers/specs/2026-12-02-filter-cascade-design.md */
(function () {
  "use strict";
  function parentSelect(form, name) {
    return form.querySelector('select[name="' + name + '"]');
  }
  function note(form, text) {
    var box = form.querySelector("[data-cascade-note]");
    if (!box) {
      box = document.createElement("p");
      box.className = "small filter-cascade__note";
      box.setAttribute("data-cascade-note", "");
      box.setAttribute("data-no-tip", "");
      box.setAttribute("role", "status");
      form.appendChild(box);
    }
    box.textContent = text || "";
    box.hidden = !text;
  }
  function labelOf(select) {
    var label = select.closest("label");
    var text = select.getAttribute("data-cascade-label") || (label ? label.childNodes[0].textContent : "") || "";
    return text.replace(/[：:\s]+$/, "").trim() || "這一欄";
  }
  function fits(option, form, parents) {
    return parents.every(function (name) {
      var raw = option.getAttribute("data-p-" + name);
      if (raw === null) { return true; }
      var parent = parentSelect(form, name);
      if (!parent || !parent.value) { return true; }
      return raw.split("|").indexOf(parent.value) !== -1;
    });
  }
  function refresh(form, changed) {
    var messages = [];
    form.querySelectorAll("select[data-cascade-parent]").forEach(function (child) {
      var parents = child.getAttribute("data-cascade-parent").split(/\s+/).filter(Boolean);
      if (changed && parents.indexOf(changed.name) === -1) { return; }
      var lost = null;
      Array.prototype.forEach.call(child.options, function (option) {
        var ok = fits(option, form, parents);
        option.hidden = !ok;
        option.disabled = !ok;
        if (!ok && option.selected) { lost = option.textContent.trim(); }
      });
      if (lost !== null) {
        child.selectedIndex = 0;
        if (changed) {
          var parentText = changed.options[changed.selectedIndex] ? changed.options[changed.selectedIndex].textContent.trim() : "";
          messages.push(labelOf(child) + "已改回「" + child.options[0].textContent.trim() + "」：「" + lost + "」不在「" + parentText + "」裡。");
        }
        child.dispatchEvent(new Event("change", { bubbles: true }));
      }
    });
    if (changed) { note(form, messages.join(" ")); }
  }
  function init() {
    document.querySelectorAll("form").forEach(function (form) {
      if (!form.querySelector("select[data-cascade-parent]")) { return; }
      refresh(form, null);
      form.addEventListener("change", function (event) {
        var select = event.target;
        if (select && select.tagName === "SELECT" && select.name) { refresh(form, select); }
      });
    });
  }
  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", init); } else { init(); }
  window.FilterCascade = { refresh: refresh };
})();
