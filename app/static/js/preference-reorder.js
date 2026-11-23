(() => {
  const list = document.querySelector("[data-preference-reorder]");
  if (!list || !window.PointerEvent) return;
  const status = document.querySelector("[data-preference-status]");
  const token = list.querySelector('input[name="csrf_token"]').value;
  const rows = () => [...list.children];
  let drag;
  let saving = false;

  function labels() {
    rows().forEach((row, index, items) => {
      row.querySelector(".target-ranking__number").textContent = (index + 1) + ".";
      row.querySelector('[name="move"][value="up"]').disabled = index === 0;
      row.querySelector('[name="move"][value="down"]').disabled = index === items.length - 1;
    });
  }

  list.querySelectorAll("[data-preference-grip]").forEach(grip => { grip.hidden = false; });
  status.textContent = "拖曳志願旁的握把可調整順序，放開後自動儲存。";

  list.addEventListener("pointerdown", event => {
    const grip = event.target.closest("[data-preference-grip]");
    if (!grip || event.button !== 0 || saving || drag) return;
    event.preventDefault();
    const row = grip.closest("li");
    drag = { row, original: rows(), pointer: event.pointerId };
    row.classList.add("is-reordering");
    list.setPointerCapture(event.pointerId);
  });

  list.addEventListener("pointermove", event => {
    if (!drag || event.pointerId !== drag.pointer) return;
    const ordered = rows();
    const next = ordered.filter(row => row !== drag.row).find(row => {
      const box = row.getBoundingClientRect();
      return event.clientY < box.top + box.height / 2;
    });
    if (drag.row.nextElementSibling === (next || null)) return;
    const before = ordered.map(row => row.getBoundingClientRect().top);
    list.insertBefore(drag.row, next || null);
    labels();
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    ordered.forEach((row, index) => {
      const shift = before[index] - row.getBoundingClientRect().top;
      if (shift) row.animate([{ transform: `translateY(${shift}px)` }, { transform: "none" }], { duration: 160 });
    });
  });

  async function finish(event) {
    if (!drag || event.pointerId !== drag.pointer) return;
    const { row, original } = drag;
    drag = null;
    row.classList.remove("is-reordering");
    if (event.type !== "pointerup") {
      list.append(...original);
      labels();
      return;
    }
    const ordered = rows();
    if (ordered.every((item, index) => item === original[index])) return;
    saving = true;
    status.textContent = "正在儲存志願順序…";
    const data = new URLSearchParams({ csrf_token: token, reorder: "1" });
    ordered.forEach(item => data.append("program_id", item.dataset.preferenceId));
    try {
      const response = await fetch(list.dataset.saveUrl, { method: "POST", body: data });
      if (!response.ok || response.redirected || !(await response.json()).saved) throw new Error();
      status.textContent = "志願順序已儲存。";
    } catch {
      list.append(...original);
      labels();
      status.textContent = "無法確認順序是否已儲存。請重新整理後再試。";
    } finally {
      saving = false;
    }
  }
  ["pointerup", "pointercancel", "lostpointercapture"].forEach(type => list.addEventListener(type, finish));
})();
