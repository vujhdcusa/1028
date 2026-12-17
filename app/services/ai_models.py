"""管理員「AI 模型設定」頁的資料（2026-11-28，G8）：每家 AI 現在用哪個模型、自傳另外用的本機模型、本機已下載的模型。

模型存在 `system_settings`（ai.model.<名稱>），跟「AI 設定」頁同一份，沒有第二份設定；
`ai_gateway.save_models` 負責存並寫操作紀錄。`OLLAMA_MODEL` 只有 .env 設 AUTOBIOGRAPHY_AI_PROVIDER=ollama 時才用得到。
"""
import json
import urllib.request

from flask import current_app

from app.services import ai_gateway

# 每家 AI 的預設模型適合做什麼（白話）
PROVIDER_NOTES = {
    "gemini": "速度快、價格低，適合大部分文字整理（自傳草稿、摘要、簡章擷取）。日常預設用它。",
    "openai": "也可以接 DeepSeek、Groq 等相容服務；適合當第二順位備援。",
    "anthropic": "文字理解與改寫品質好，適合自傳與長篇簡章；單價比 Gemini Flash 高。",
    "ollama": "在本機執行、不連外網；個資不出校。小模型讀長篇簡章比較不準，建議放最後當備援。",
    "chatgpt": "透過桌面版橋接，慢且一次只能一個，只當最後備案。",
}

# 常見本機模型的用途（比對名稱開頭）；沒列到的顯示「請自行測試」
LOCAL_MODEL_NOTES = (
    ("qwen3.5", "目前預設。12-14 用 26 題簡章比較，答對最多（22 題），8 GB 顯示卡放得下。"),
    ("qwen2.5-coder", "程式碼取向的 7B 小模型，自傳段落可用；讀長篇簡章不準。"),
    ("qwen2.5", "舊的預設。14B 同一份 26 題只對 15 題，8 GB 顯示卡放不下、會變慢。"),
    ("llama", "通用英文為主的模型，中文表現普通。"),
    ("gemma", "通用小模型，中文可用，速度快。"),
)


# 功能 A-18｜共用程式
def note_for_local(name):
    lowered = (name or "").lower()
    for prefix, text in LOCAL_MODEL_NOTES:
        if lowered.startswith(prefix):
            return text
    return "還沒有用途說明，請自行測試後再決定。"


# 功能 A-18｜共用程式
def installed_ollama(timeout=3):
    """本機 Ollama 已下載的模型清單。回傳 (名稱清單, 錯誤說明)；連不上不會丟例外。"""
    url = (current_app.config.get("OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/") + "/api/tags"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
        return [item.get("name") for item in data.get("models", []) if item.get("name")], None
    except Exception:
        return [], "連不上本機 Ollama（可能沒開），所以看不到已下載的模型。"


# 整理每家 AI 的啟用狀態、模型、金鑰是否設定，給「AI 模型設定」頁顯示
# 讀寫的資料表：系統設定
# 功能 A-18｜共用程式
def overview():
    enabled = set(ai_gateway.order())
    rows = [{"name": name, "label": spec["label"], "model": ai_gateway.model(name), "default": spec["default_model"],
             "enabled": name in enabled, "note": PROVIDER_NOTES.get(name, "")}
            for name, spec in ai_gateway.PROVIDERS.items()]
    installed, error = installed_ollama()
    for row in rows:   # 有啟用但其實用不了，要直接寫在那一列，不然學生按了 AI 才發現
        if row["name"] == "ollama" and row["enabled"]:
            if error:
                row["problem"] = "本機 Ollama 沒有開，這一家現在用不了。"
            elif row["model"] not in installed:
                row["problem"] = f"這台電腦還沒下載 {row['model']}，這一家現在用不了。"
    from app.services.autobiography_service import ollama_ready
    return {"rows": rows, "autobiography_model": (current_app.config.get("OLLAMA_MODEL") or "") if ollama_ready() else "",
            "installed": [{"name": n, "note": note_for_local(n)} for n in installed], "installed_error": error}
