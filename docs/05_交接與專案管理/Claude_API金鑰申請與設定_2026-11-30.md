# Claude API 金鑰申請與設定（口試用）

> **2026-11-30 晚：使用者改用 Gemini 免費金鑰，本文件不用照做**，請看 `Gemini免費金鑰申請與設定_2026-11-30.md`。

2026-11-30 Claude 整理。使用者決定口試時系統的 AI 改用 Claude API。

## 先分清楚兩件事

| | Claude Max（訂閱） | Claude API（金鑰） |
| --- | --- | --- |
| 用途 | 你自己在 claude.ai、Claude Code 用 Claude | 讓「學習歷程系統」呼叫 Claude |
| 付費 | 每月固定費用 | 預先儲值，用多少扣多少 |
| 在哪裡辦 | claude.ai → 左下角帳號 →「Settings」→「Billing」→ 選 Max | https://console.anthropic.com （Claude 開發者平台） |

**升級 Max 不會送 API 金鑰，API 額度也要另外儲值。** 兩個可以都辦，互不影響。

## 申請 API 金鑰

1. 開 https://console.anthropic.com ，用你的帳號登入（可以和 claude.ai 同一個信箱）。
2. 左邊「Billing」→ 加信用卡 →「Buy credits」儲值。口試只用一天，儲值最低金額就夠，建議同時打開「用完提醒」。
3. 左邊「API Keys」→「Create Key」，名稱填 `學習歷程口試`。
4. 金鑰只會顯示一次，複製後**直接貼到下一節的檔案**，不要貼在對話、文件、截圖或 git 裡。

## 放進系統

1. 用記事本打開 `D:\democase\ai\.env`（公開站和各工作目錄都會往上找到這個檔）。
2. 加一行：`ANTHROPIC_API_KEY=你的金鑰`，存檔。
3. 告訴 Claude「金鑰放好了」，由 Claude 重開公開站 5097（公開站啟動檔目前寫 `AI_PROVIDER=ollama`，要一起改），再用管理員帳號到「AI 設定」把 Anthropic Claude 排第一、模型選 `claude-haiku-5-5`（便宜、快；要寫得更好可選 `claude-sonnet-5-5`），最後用小助手、自傳草稿各實跑一次。

## 注意

- 送給 AI 的內容系統會先遮蔽姓名、學號、電話、地址；缺曠資料不會送出（專題規則第 8 節）。
- 口試結束後，到 console「API Keys」把這把金鑰停用，並從 `.env` 刪掉那一行。
