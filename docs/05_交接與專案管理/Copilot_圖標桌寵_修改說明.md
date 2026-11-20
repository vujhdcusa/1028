# Copilot 圖標桌寵修改說明

## 做法
- 批次生成頁移除自訂白色小人角色與原 `.batch-pet-*` 漫遊層，只保留既有的 `.assistant__toggle` 圓形圖標。
- 生成期間依目前輪詢到的 `running` 校系捲動並移動圖標至 A4 紙張右上角旁，完成後依序顯示 Ciallo 泡泡；全部完成後還原圖標位置並停留完成泡泡。
- 圖標施法期間攔截點擊，並提供魔法棒、星星、肌肉手臂及表情外觀；失敗、完成與待命都有對應泡泡與表情。
-沿用既有批次啟動、輪詢、重試與引導題連結流程，未修改 Python。
- 已補齊標楷體白紙黑字、生成中淡灰占位線、完成章、375px 手機版與減少動態設定。

## 檔案清單
- `app/templates/student_autobiography_batch.html`
- `app/static/js/pet-batch.js`
- `app/static/css/design-system.css`
- `docs/05_交接與專案管理/Copilot_圖標桌寵_修改說明.md`
