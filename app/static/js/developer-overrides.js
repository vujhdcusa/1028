/* 套用管理員已確認的文字／顏色設定；沒有設定時不改動畫面。 */
(async () => {
  try {
    const response = await fetch(`/api/developer-overrides?path=${encodeURIComponent(location.pathname)}`, {
      credentials: "same-origin",
      headers: { Accept: "application/json" },
    });
    if (!response.ok) return;
    const data = await response.json();
    for (const override of data.overrides || []) {
      let element;
      try { element = document.querySelector(override.selector); } catch { continue; }
      if (!element) continue;
      if (override.text && element.children.length === 0 && !element.matches("input, textarea, select, [contenteditable]")) {
        element.textContent = override.text;
      }
      if (override.color && /^#[0-9a-f]{6}$/i.test(override.color)) {
        element.style.setProperty("color", override.color);
      }
    }
  } catch { /* 網路失敗不影響原頁面 */ }
})();
