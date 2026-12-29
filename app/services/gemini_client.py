"""呼叫 Google Gemini，要求回傳固定格式的 JSON，或進行有工具呼叫的對話。

只用 Python 內建的 urllib，不需要另外安裝套件。
設定（放在 .env，不要 commit 金鑰）：
    AI_ENABLED=true
    AI_PROVIDER=gemini
    AI_API_KEY=你的金鑰（Google AI Studio 申請）
    GEMINI_MODEL=gemini-2.5-flash   （可省略）
"""

import base64
import json
import re
import time
import urllib.error
import urllib.request

from flask import current_app

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_RETRY_WAIT = 30  # 遇到「每分鐘次數用完」最多等幾秒再試一次


# 功能 A-07、C-06、S-06、S-26、S-39、S-40、S-53、S-66、S-69、T-02、T-12、T-18｜共用程式
OUT_OF_CREDIT = "Google AI 的預付額度用完了"      # HTTP 402；再試也沒用，要儲值才會恢復


class AIUnavailable(RuntimeError):
    """AI 沒有設定，或呼叫失敗。訊息是給使用者看的中文。"""


# Gemini AI 是否已設定可用
# 功能 A-07、C-06、S-53、S-66、S-67、S-69｜共用程式
def ai_ready():
    """可不可以直接呼叫 Gemini。啟動檔要開著 Gemini，而且管理員在「AI 設定」頁存過順序的話，Gemini 要排第一。
    （12-17：原本只看啟動檔，管理員切成只用本機 AI 之後，小助手與自傳還是會送到 Gemini。）"""
    config = current_app.config
    if not (config.get("AI_ENABLED") and config.get("AI_PROVIDER") == "gemini" and config.get("AI_API_KEY")):
        return False
    from app.services import ai_gateway
    return ai_gateway.order()[:1] == ["gemini"]


# 讀寫的資料表：系統設定
# 功能 A-07、S-53、S-66、S-69｜共用程式
def admin_enabled():
    """管理員在「AI 設定」頁啟用了 Gemini，而且 .env 有金鑰。每次呼叫都重讀設定，所以切換後不用重開就生效
    （11-30 使用者：公開站啟動檔用本機 Ollama，報告當天要能由系統管理員一切換就改用 Gemini）。"""
    if not current_app.config.get("AI_API_KEY"):
        return False
    from app.services import ai_gateway
    return "gemini" in ai_gateway.order()


def _retry_delay(error_body):
    """從 429 回應裡讀出 Google 建議等待的秒數（例如 "17s"）。"""
    match = re.search(r'"retryDelay":\s*"(\d+)', error_body)
    return int(match.group(1)) + 1 if match else 10


BUSY_CODES = (500, 502, 503, 504)  # Google 那邊忙或暫時故障（2026-11-04 上傳獎懲記錄實測 503）
BUSY_WAITS = (2, 4)  # 同一個模型忙時，等 2 秒、4 秒各再試一次
DEFAULT_FALLBACK_MODEL = "gemini-flash-lite-latest"  # 主要模型一直忙就換這個較輕的（小助手本來就用它）


def _post(body, api_key, opener, model=None):
    """送出請求並回傳 JSON。

    - 429（每分鐘次數用完）：等 Google 建議的秒數再試一次。
    - 5xx（伺服器忙）：同模型再試兩次，還是忙就換備用模型（GEMINI_FALLBACK_MODEL，設空字串可關閉）。
    """
    if not api_key and not (ai_ready() or admin_enabled()):
        raise AIUnavailable("學校的 AI 目前沒有開啟，請稍後再試或洽系統管理員。")  # 設定方式寫在 .env.example，不給學生看變數名
    config = current_app.config
    from app.services import ai_gateway
    primary = model or ai_gateway.model("gemini")   # 12-17：照「AI 模型設定」頁存的；沒存過才用 .env 的 GEMINI_MODEL
    backup = config.get("GEMINI_FALLBACK_MODEL", DEFAULT_FALLBACK_MODEL)
    models = [primary] + ([backup] if backup and backup != primary else [])
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key or config["AI_API_KEY"]}
    busy_code = None
    for current in models:
        request = urllib.request.Request(API_URL.format(model=current), data=data, headers=headers, method="POST")
        rate_retried = False
        attempt = 0
        while True:
            try:
                with opener(request, timeout=120) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    wait = _retry_delay(exc.read().decode("utf-8", "ignore") if exc.fp else "")
                    if not rate_retried and wait <= MAX_RETRY_WAIT:
                        rate_retried = True
                        time.sleep(wait)
                        continue
                    if wait > 3600:
                        raise AIUnavailable("今天的 AI 免費額度已經用完了，明天會自動恢復；急用可以改用自己的金鑰。") from None
                    raise AIUnavailable("AI 額度暫時用完了（每分鐘次數有限制），請過一分鐘再試，或改用自己的金鑰。") from None
                if exc.code in (400, 401, 403):
                    raise AIUnavailable(f"金鑰無效或沒有權限（HTTP {exc.code}），請確認金鑰是否正確。") from None
                if exc.code in BUSY_CODES:
                    busy_code = exc.code
                    if attempt < len(BUSY_WAITS):
                        time.sleep(BUSY_WAITS[attempt])
                        attempt += 1
                        continue
                    break  # 這個模型一直忙：換下一個模型
                if exc.code == 402:
                    raise AIUnavailable(f"{OUT_OF_CREDIT}，要由系統管理員到 Google AI Studio 儲值後才能再用。") from None
                raise AIUnavailable(f"Gemini 回應錯誤（HTTP {exc.code}），請稍後再試。") from None
            except (urllib.error.URLError, TimeoutError):
                # from None：不把原始錯誤（可能含請求內容）串進例外，避免金鑰出現在錯誤紀錄
                raise AIUnavailable("連不到 Gemini，請確認網路後再試一次。") from None
    raise AIUnavailable(f"Google 的 AI 現在太忙（HTTP {busy_code}），已經重試並換過備用模型，請過幾分鐘再試。") from None


# 讀寫的資料表：系統設定
# 功能 S-53、S-66、S-69｜共用程式
def generate_json(prompt, schema, files=None, api_key=None, opener=urllib.request.urlopen, uploaded=None, model=None):
    """送出提示詞（可附 PDF 或圖片），回傳 Gemini 依 schema 產生的 dict。

    files：[(MIME 類型, 檔案 bytes), ...]
    api_key：學生自己的金鑰，只用這一次；不會存檔、不寫進紀錄。沒給就用 .env 的學校金鑰。
    opener：測試時可以換成假的，不會真的連網路。
    uploaded：已用 File API 上傳的大檔案 [(MIME 類型, file_uri), ...]
    """
    parts = [{"text": prompt}]
    for mime_type, data in files or []:
        parts.append({"inline_data": {"mime_type": mime_type, "data": base64.b64encode(data).decode("ascii")}})
    for mime_type, uri in uploaded or []:
        parts.append({"file_data": {"mime_type": mime_type, "file_uri": uri}})
    payload = _post({
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema, "temperature": 0.4},
    }, api_key, opener, model=model)
    try:
        return json.loads(payload["candidates"][0]["content"]["parts"][0]["text"])
    except (KeyError, IndexError, json.JSONDecodeError):
        raise AIUnavailable("Gemini 回傳的格式不正確，請再試一次。") from None


# 讀寫的資料表：系統設定
def chat(contents, tools, system_instruction, api_key=None, opener=urllib.request.urlopen):
    """多輪對話＋工具呼叫（function calling），回傳模型這一輪的 content（可能是文字或工具呼叫）。

    contents：對話紀錄，格式為 [{"role": "user"/"model", "parts": [...]}]
    tools：工具說明（functionDeclarations），讓 AI 自己決定要查什麼
    """
    body = {
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.3},
    }
    if tools:
        body["tools"] = [{"functionDeclarations": tools}]
    payload = _post(body, api_key, opener, model=current_app.config.get("ASSISTANT_MODEL"))
    try:
        return payload["candidates"][0]["content"]
    except (KeyError, IndexError):
        raise AIUnavailable("小助手這次沒有產生回答，請換個方式再問一次。") from None


# 讀寫的資料表：系統設定
def search_web(query, api_key=None, opener=urllib.request.urlopen):
    """讓 Gemini 用內建的 Google 搜尋找網頁（grounding），回傳 {"text": 摘要, "sources": [{"title", "uri"}]}。

    sources 的 uri 多半是 Google 的轉址連結，呼叫端要自己追到真正的網址再判斷是不是官方來源。
    Google 搜尋工具不能和 JSON 格式輸出一起用，所以這裡只拿文字與來源清單。
    """
    payload = _post({
        "contents": [{"role": "user", "parts": [{"text": (
            "請用 Google 搜尋找臺灣官方招生資料（學校或政府網站上的招生簡章、備審資料準備指引），"
            "只列出跟這個查詢直接相關的官方頁面或 PDF，用一兩句話說明找到什麼。\n查詢：" + query)}]}],
        "tools": [{"google_search": {}}],
        "generationConfig": {"temperature": 0.2},
    }, api_key, opener)
    try:
        candidate = payload["candidates"][0]
    except (KeyError, IndexError):
        raise AIUnavailable("Gemini 這次沒有回傳搜尋結果，請再試一次。") from None
    text = "".join(part.get("text", "") for part in candidate.get("content", {}).get("parts", []))
    chunks = (candidate.get("groundingMetadata") or {}).get("groundingChunks") or []
    sources = [{"title": chunk["web"].get("title", ""), "uri": chunk["web"]["uri"]}
               for chunk in chunks if isinstance(chunk.get("web"), dict) and chunk["web"].get("uri")]
    return {"text": text.strip(), "sources": sources}
