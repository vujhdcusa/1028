/* 成績單確認頁：OCR 漏掉的科目自己補（2026-12-01 使用者：「掃描之後也能新增一列貼上成績吧」）
   - ＋ 新增一列：加一列空白（科目、學分、成績、學期、年級）
   - 一次貼上多列：從學校「查歷年成績」複製的表格，一行一門課；每行最後兩個數字當「學分、成績」，前面的字當科目名稱
     （表格常見的學年期、選課別等欄位會被略過：只取最後兩個 0～100 的數字）
   欄位名稱 added_*，跟著原本的確認表單送出，後端照原本的規則檢查。 */
(() => {
  const box = document.querySelector("[data-added-courses]");
  if (!box) return;
  const body = box.querySelector("[data-added-body]");
  const template = box.querySelector("[data-added-template]");
  const status = box.querySelector("[data-added-status]");
  const say = (text) => { if (status) status.textContent = text || ""; };

  const addRow = (values = {}) => {
    body.append(template.content.cloneNode(true));
    const row = body.lastElementChild;
    for (const [name, value] of Object.entries(values)) {
      const field = row.querySelector(`[name="added_${name}"]`);
      if (field && value !== undefined && value !== null) field.value = value;
    }
    return row;
  };

  box.querySelector("[data-added-add]")?.addEventListener("click", () => {
    addRow().querySelector("input")?.focus();
  });
  box.addEventListener("click", (event) => {
    const remove = event.target.closest("[data-added-remove]");
    if (remove) remove.closest("[data-added-row]")?.remove();
  });

  // 12-28 測試報告 F031：沒填科目名稱、或學分成績填負數的列，送出前就說清楚，不讓整列默默不見、也不必重打
  box.closest("form")?.addEventListener("submit", (event) => {
    for (const row of body.querySelectorAll("[data-added-row]")) {
      const fields = [...row.querySelectorAll("input, select")];
      const name = row.querySelector('[name="added_course_name"]');
      const bad = fields.find((field) => !field.checkValidity());
      const nameless = !name.value.trim() && fields.some((field) => field !== name && field.value);
      if (!bad && !nameless) continue;
      event.preventDefault();
      event.stopImmediatePropagation();
      say(nameless ? "補上的科目有一列沒有填科目名稱，請補上，或按 ✕ 刪掉那一列。"
        : `補上的「${bad.getAttribute("aria-label")}」要填 0～${bad.max} 的整數。`);
      (nameless ? name : bad).focus();
      return;
    }
  }, true);

  const parseLine = (line) => {
    const cells = line.split(/\t+|\s{2,}|\s(?=\d+(?:\.\d+)?(?:\s|$))/).map((cell) => cell.trim()).filter(Boolean);
    const numbers = [];
    const words = [];
    cells.forEach((cell) => {
      if (/^\d{1,3}(?:\.\d+)?$/.test(cell) && Number(cell) <= 100) numbers.push(cell);
      else words.push(cell);
    });
    if (numbers.length < 2) return null;
    const name = words.filter((word) => !/^(必|選|必修|選修|\d{3,4}|上|下)$/.test(word)).join(" ").trim();
    if (!name) return null;
    const [credits, score] = numbers.slice(-2);
    return { course_name: name, credits: String(Math.round(Number(credits))), score: String(Math.round(Number(score))) };
  };

  box.querySelector("[data-added-paste-go]")?.addEventListener("click", () => {
    const area = box.querySelector("[data-added-paste]");
    const lines = (area?.value || "").split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
    let added = 0;
    let skipped = 0;
    lines.forEach((line) => {
      const parsed = parseLine(line);
      if (parsed) { addRow(parsed); added += 1; } else { skipped += 1; }
    });
    if (area && added) area.value = "";
    say(added ? `已加入 ${added} 列${skipped ? `，${skipped} 行看不出科目、學分、成績沒有加` : ""}；請補上學期、年級後再確認。`
      : "看不出科目、學分、成績，請一行一門課，例如「網頁設計 2 88」。");
  });
})();
