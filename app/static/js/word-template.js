// 線上填學校的 Word 表（範本）：還有幾格空白、有沒有存、離開前提醒。
(function () {
  const form = document.querySelector("[data-word-template]");
  if (!form) return;
  const left = form.querySelector("[data-sf-left]");
  const saved = form.querySelector("[data-sf-saved]");
  const blanks = [...form.querySelectorAll(".wt-blank")];
  let dirty = form.dataset.dirty === "1";
  const initial = saved.textContent;

  function grow(area) {          // 舊瀏覽器不會自己變高
    if (CSS.supports("field-sizing", "content")) return;
    area.style.height = "auto";
    area.style.height = `${area.scrollHeight}px`;
  }

  function refresh() {
    const empty = blanks.filter((area) => !area.value.trim());
    left.textContent = empty.length ? `還有 ${empty.length} 格空白（有些可以不填）：` : "每一格都有寫了";
    empty.slice(0, 3).forEach((area) => {
      const jump = document.createElement("button");
      jump.type = "button";
      jump.className = "sf-jump";
      jump.textContent = area.dataset.label;
      jump.addEventListener("click", () => area.focus());
      left.append(jump);
    });
  }

  form.addEventListener("input", (event) => {
    dirty = true;
    saved.textContent = "還沒儲存";
    if (event.target.matches(".wt-blank")) {
      grow(event.target);
      const most = event.target.maxLength;
      if (most < 1000) saved.textContent = `${event.target.value.length}／${most} 字`;
    }
    if (event.target.matches("[data-wt-photo]")) {
      const file = event.target.files[0];
      event.target.parentElement.querySelector("[data-photo-name]").textContent = file ? file.name : "選照片（JPG、PNG）";
    }
  });
  form.addEventListener("change", refresh);
  form.addEventListener("focusout", () => { saved.textContent = dirty ? "還沒儲存" : initial; });
  form.addEventListener("submit", (event) => {
    dirty = false;
    if (event.submitter && event.submitter.value === "download") saved.textContent = "已送出，檔案下載中";
  });
  window.addEventListener("beforeunload", (event) => { if (dirty) event.preventDefault(); });
  blanks.forEach(grow);
  refresh();
})();
