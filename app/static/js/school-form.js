// 線上填學校指定表件（/student/targets/<校系>/school-forms/<第幾張>/fill）。
// 紙上只有學校原本的字；還差哪幾格、字數、要不要交表 B，都顯示在紙外面的那一列。
(function () {
  const form = document.querySelector("[data-school-form]");
  if (!form) return;
  const field = (name) => form.elements[name];
  const filled = (name) => Boolean(field(name).value.trim());
  const left = form.querySelector("[data-sf-left]");
  const saved = form.querySelector("[data-sf-saved]");
  let dirty = form.dataset.dirty === "1";

  function missing() {   // 和 school_form_answers.py 的 missing() 同一套
    const list = [];
    const need = (label, name, ok) => { if (!ok) list.push([label, name]); };
    need("個人特質", "traits", filled("traits"));
    need("修課紀錄", "course_1", [1, 2, 3].some((n) => filled(`course_${n}`)));
    const titled = [1, 2].filter((n) => filled(`project_${n}_title`));
    need("課程學習成果", "project_1_title", titled.length);
    titled.forEach((n) => {
      need(`成果 ${n} 的簡述`, `project_${n}_summary`, filled(`project_${n}_summary`));
      need(`成果 ${n} 是個人還是小組完成`, `project_${n}_done_by`, filled(`project_${n}_done_by`));
    });
    need("多元表現", "other_1", [1, 2, 3].some((n) => filled(`other_${n}`)));
    return list;
  }

  function refresh() {
    const list = missing();
    left.textContent = list.length ? `還有 ${list.length} 格要填：` : "都填好了";
    list.forEach(([label, name]) => {
      const jump = document.createElement("button");
      jump.type = "button";
      jump.className = "sf-jump";
      jump.textContent = label;
      jump.addEventListener("click", () => {
        const target = field(name);
        (target.length && !target.tagName ? target[0] : target).focus();
      });
      left.append(jump);
    });
    form.querySelector("[data-sf-team]").hidden = ![1, 2].some((n) => field(`project_${n}_done_by`).value === "team");
  }

  function showSaved(text) { saved.textContent = text; }
  const state = () => (dirty ? "還沒儲存" : "已儲存");
  const initial = saved.textContent;
  form.querySelectorAll(".sf-text").forEach((area) => {
    const count = () => showSaved(`${area.value.length}／${area.maxLength} 字`);
    area.addEventListener("focus", count);
    area.addEventListener("input", () => setTimeout(count));
    area.addEventListener("blur", () => showSaved(dirty ? state() : initial));
  });

  form.addEventListener("input", (event) => {
    const match = /^project_(\d)_title$/.exec(event.target.name || "");
    if (match) {  // 從清單選了自己的作品，簡述還空著就一起帶出來
      const option = [...document.querySelectorAll("#sf-projects option")].find((item) => item.value === event.target.value);
      const summary = field(`project_${match[1]}_summary`);
      if (option && !summary.value.trim()) summary.value = option.dataset.summary;
    }
    dirty = true;
    showSaved(state());
    refresh();
  });

  form.addEventListener("submit", (event) => {
    dirty = false;
    // 下載時頁面不會換，自己把狀態改掉；下載失敗時伺服器會回到這一頁說明原因
    if (event.submitter && event.submitter.value === "download") showSaved("已儲存，正在下載");
  });
  window.addEventListener("beforeunload", (event) => { if (dirty) event.preventDefault(); });
  refresh();
})();
