// 線上填其他學校的表：學校那一頁是底圖，空格疊在上面。
// 字級規則和 app/services/school_form_fields.py 的 _layout() 同一套：先用學校的字級，短格子放不下就縮小，長文放不下就加頁。
(function () {
  const form = document.querySelector("[data-school-form-pdf]");
  if (!form) return;
  const MIN_SIZE = 7;
  const LEADING = 1.4;
  const left = form.querySelector("[data-sf-left]");
  const saved = form.querySelector("[data-sf-saved]");
  const base = Number(form.dataset.size);
  const onePage = form.dataset.onePage === "1";
  const fields = [...form.querySelectorAll(".sp-field")];
  let dirty = form.dataset.dirty === "1";

  const over = (field) => field.scrollHeight > field.clientHeight + 3 || field.scrollWidth > field.clientWidth + 2;

  function textHeight(field) {
    const keep = field.style.height;
    field.style.height = "0";
    const height = field.scrollHeight;
    field.style.height = keep;
    return height;
  }

  // 稿紙：沒在打字時，一格放一個字，和下載的 PDF 同一個位置（英文字比較窄，光靠字距對不齊格子）
  function cells(field) {
    const across = Number(field.dataset.across);
    const rows = field.value ? field.value.split("\n").flatMap((line) => {
      const chars = [...line];
      const parts = [];
      for (let n = 0; n < Math.max(chars.length, 1); n += across) parts.push(chars.slice(n, n + across));
      return parts;
    }) : [];
    const sheet = field.nextElementSibling;
    sheet.replaceChildren(...rows.flatMap((row, y) => row.map((char, x) => {
      const cell = document.createElement("span");
      cell.textContent = char;
      cell.style.gridArea = `${y + 1} / ${x + 1}`;
      return cell;
    })));
    return rows.length <= Math.round(Number(field.dataset.height) / Number(field.dataset.gap));
  }

  function fit(field) {   // 回傳 "ok"、"more"（會加頁）、"long"（放不下）
    const height = Number(field.dataset.height);
    const gap = Number(field.dataset.gap || 0);
    const long = Boolean(gap) || height > Number(form.dataset.long);
    let size = gap ? Math.min(base, gap * 0.72) : base;
    const apply = () => {
      field.style.setProperty("--size", size);
      field.style.setProperty("font-size", `calc(${size} * var(--u))`, "important");   // 手機規定至少 16px，會量成放不下
      field.style.setProperty("--lead", gap || size * LEADING);
    };
    apply();
    if (!long) {
      field.style.setProperty("--pad", 0);
      while (size > MIN_SIZE && over(field)) { size -= 0.5; apply(); }
      if (field.tagName === "TEXTAREA" && height <= 60) {   // 小格子的字放中間
        const unit = field.clientHeight / height;
        const lines = Math.max(1, Math.round(textHeight(field) / (size * LEADING * unit)));
        field.style.setProperty("--pad", Math.max(0, (height - lines * size * LEADING) / 2 - 0.5));
      }
    }
    if (field.dataset.across) return cells(field) ? "ok" : onePage ? "long" : "more";
    if (!field.value || !over(field)) return "ok";
    return long && !onePage ? "more" : "long";
  }

  function refresh(changed) {
    (changed ? [changed] : fields).forEach((field) => {
      field.dataset.fit = fit(field);
      if (field === document.activeElement) field.style.removeProperty("font-size");     // 正在打的那格照手機規定，iPhone 才不會自己放大
    });
    const name = (field) => field.getAttribute("aria-label");
    const long = fields.filter((field) => field.dataset.fit === "long");
    const more = fields.filter((field) => field.dataset.fit === "more");
    const done = fields.filter((field) => field.value.trim()).length;
    if (long.length) left.textContent = `${name(long[0])}的字太多，學校的格子放不下`;
    else if (more.length) left.textContent = `${name(more[0])}超過一頁，下載時會照學校的表加頁`;
    else left.textContent = `${fields.length} 格填了 ${done} 格`;
  }

  form.addEventListener("input", (event) => {
    dirty = true;
    saved.textContent = "還沒儲存";
    refresh(event.target.classList.contains("sp-field") ? event.target : undefined);
  });
  form.addEventListener("focusin", (event) => event.target.style.removeProperty("font-size"));
  form.addEventListener("focusout", (event) => { if (event.target.classList.contains("sp-field")) refresh(event.target); });
  form.addEventListener("submit", (event) => {
    dirty = false;
    if (event.submitter && event.submitter.value === "download") saved.textContent = "已儲存，正在下載";
  });
  window.addEventListener("beforeunload", (event) => { if (dirty) event.preventDefault(); });
  document.fonts.ready.then(() => refresh());
  refresh();
})();
