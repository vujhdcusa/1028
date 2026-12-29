document.querySelectorAll("[data-role-preview]").forEach((workbench) => {
  const targets = [...workbench.querySelectorAll("[data-preview-target]")];
  const original = new Map(targets.map((target) => [target, target.textContent]));
  const form = workbench.querySelector("[data-role-preview-form]");
  const field = form.elements.namedItem("text");
  const scope = form.querySelector("[data-preview-scope]");
  const status = workbench.querySelector("[data-preview-status]");
  let selection = [];

  targets.forEach((target) => target.addEventListener("click", () => {
    const shared = target.dataset.previewTarget === "shared";
    selection = shared ? targets.filter((item) => item.dataset.previewTarget === "shared") : [target];
    targets.forEach((item) => item.setAttribute("aria-pressed", String(selection.includes(item))));
    const role = target.closest("[data-role-example]").getAttribute("aria-label");
    scope.textContent = shared ? "共用元件：學生、導師、科辦、管理員四個示範畫面。"
      : `單頁標題：只影響${role}。`;
    field.value = target.textContent;
    status.textContent = "";
    form.hidden = false;
    field.focus();
  }));

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const text = field.value.trim();
    if (!selection.length || !text) {
      status.textContent = "請先選取元素並輸入文字。";
      return;
    }
    selection.forEach((item) => { item.textContent = text; });
    status.textContent = `已更新 ${selection.length} 處示範文字。重新載入即可清除預覽。`;
  });

  form.querySelector("[data-preview-reset]").addEventListener("click", () => {
    original.forEach((text, target) => { target.textContent = text; });
    if (selection.length) field.value = selection[0].textContent;
    status.textContent = "已還原所有示範文字。";
  });
});
