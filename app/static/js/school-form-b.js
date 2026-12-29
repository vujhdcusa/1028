// 線上填北商表 B。紙上只有學校原本的字；還差什麼、字數、貢獻度加起來多少，都顯示在紙外面的那一列。
(function () {
  const form = document.querySelector("[data-school-form-b]");
  if (!form) return;
  const left = form.querySelector("[data-sf-left]");
  const saved = form.querySelector("[data-sf-saved]");
  const papers = [...form.querySelectorAll("[data-sf-copy]")];
  let dirty = form.dataset.dirty === "1";
  const value = (copy, row, name) => {
    const field = form.elements[`copy_${copy}_${row}_${name}`];
    return field ? field.value.trim() : "";
  };

  function missing() {   // 和 school_form_answers.py 的 missing_b() 同一套
    const list = [];
    const shown = papers.filter((paper) => !paper.hidden);
    shown.forEach((paper) => {
      const copy = paper.dataset.sfCopy;
      const mark = shown.length > 1 ? `第 ${copy} 份` : "";
      const title = form.elements[`copy_${copy}_title`];
      if (!title.value.trim()) list.push([`${mark}成果名稱`, title]);
      let total = 0;
      for (let row = 1; row <= 6; row += 1) {
        const cells = [["姓名", "name"], ["工作內容", "work"], ["貢獻度", "share"]].filter(([, key]) => row > 1 || key !== "name");
        if (row > 1 && !cells.some(([, key]) => value(copy, row, key))) continue;
        const blank = cells.filter(([, key]) => !value(copy, row, key));
        if (blank.length) list.push([`${mark}第 ${row} 列的${blank.map(([name]) => name).join("、")}`, form.elements[`copy_${copy}_${row}_${blank[0][1]}`]]);
        total += parseInt(value(copy, row, "share"), 10) || 0;
      }
      if (total !== 100) list.push([`${mark}貢獻度加起來要 100%（現在 ${total}%）`, form.elements[`copy_${copy}_1_share`]]);
    });
    return list;
  }

  function refresh() {
    const list = missing();
    left.textContent = list.length ? "還差：" : "都填好了";
    list.forEach(([label, target]) => {
      const jump = document.createElement("button");
      jump.type = "button";
      jump.className = "sf-jump";
      jump.textContent = label;
      jump.addEventListener("click", () => target.focus());
      left.append(jump);
    });
  }

  const initial = saved.textContent;
  form.querySelectorAll(".sf-text").forEach((area) => {
    const count = () => { saved.textContent = `${area.value.length}／${area.maxLength} 字`; };
    area.addEventListener("focus", count);
    area.addEventListener("input", () => setTimeout(count));
    area.addEventListener("blur", () => { saved.textContent = dirty ? "還沒儲存" : initial; });
  });
  form.addEventListener("input", () => { dirty = true; saved.textContent = "還沒儲存"; refresh(); });
  const more = form.querySelector("[data-sf-more]");
  if (more) {
    more.addEventListener("click", () => {
      const next = papers.find((paper) => paper.hidden);
      next.hidden = false;
      more.parentElement.hidden = true;
      next.querySelector("input").focus();
      refresh();
    });
  }
  form.addEventListener("submit", (event) => {
    dirty = false;
    if (event.submitter && event.submitter.value === "download") saved.textContent = "已儲存，正在下載";
  });
  window.addEventListener("beforeunload", (event) => { if (dirty) event.preventDefault(); });
  refresh();
})();
