"""AI 統一入口：多家 AI 依管理員設定的順序自動切換，而且只送去識別化後的文字（2026-11-11 使用者決定）。

規則：
- 管理員在「AI 設定」頁選要用哪幾家、模型、先後順序；前一家額度用完或連不上，自動換下一家。
- 金鑰只放 .env（AI_API_KEY＝Gemini、OPENAI_API_KEY、ANTHROPIC_API_KEY），不存資料庫、畫面只顯示有沒有設定。
- **AI 不能讀圖片**：這裡沒有傳檔案的參數。文件一律在本機轉成文字——PDF 先抽文字層，抽不到（掃描檔）
  或本來就是圖片，就用系統後端的 OCR 辨識成文字——再經過 deidentify.redact 去識別化，才放進提示。
"""
import re
import json
import tempfile
import threading
import time
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path

from flask import current_app

from app.extensions import db
from app.models import SystemSetting
from app.services.deidentify import redact
from app.services.gemini_client import AIUnavailable

ORDER_KEY = "ai.order"
MODEL_KEY = "ai.model.{}"
PROVIDERS = {
    "gemini": {"label": "Google Gemini", "key_env": "AI_API_KEY", "default_model": "gemini-2.5-flash"},
    "openai": {"label": "OpenAI 或相容服務（DeepSeek、Groq 等）", "key_env": "OPENAI_API_KEY",
               "default_model": "gpt-4o-mini"},
    "anthropic": {"label": "Anthropic Claude", "key_env": "ANTHROPIC_API_KEY", "default_model": "claude-haiku-5-5"},
    "ollama": {"label": "本機 Ollama（不連外網）", "key_env": None, "default_model": "qwen3.5:9b"},
    "chatgpt": {"label": "ChatGPT 桌面版橋接（慢、一次一個、電腦要開著；備案用）", "key_env": None,
                "default_model": "chatgpt-desktop"},
}
DISABLED = "管理員已關閉這項 AI 功能"  # 總覽頁每個功能的開關關掉時，對使用者顯示的同一句話（G9）
MIN_TEXT = 20  # PDF 文字層少於這麼多字，當成掃描檔改用 OCR
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}


# ---------- 設定 ----------

def _setting(key):
    row = SystemSetting.query.filter_by(key=key).first()
    return row.value if row else None


def _set(key, value, actor):
    row = SystemSetting.query.filter_by(key=key).first()
    if row is None:
        row = SystemSetting(key=key, value=value)
        db.session.add(row)
    row.value = value
    row.updated_by_id = actor.id if actor else None


# 讀寫的資料表：系統設定
# 功能 A-07、A-11、A-16、A-18、A-30、C-06、F-28、S-06、S-26、S-39、S-40、S-53｜共用程式
# 功能 S-66、S-67、S-69、T-02、T-12、T-18、T-23｜共用程式
def order():
    """啟用中的 AI，依優先順序。沒設定過就沿用 .env：有開 Gemini 就用 Gemini；本機 Ollama 要管理員自己開。"""
    saved = _setting(ORDER_KEY)
    if saved is not None:
        return [name for name in saved.split(",") if name in PROVIDERS]
    config = current_app.config
    # 11-26：啟動檔可用 AI_ENABLED=true、AI_PROVIDER=ollama 直接開本機 AI（展示站每次重建資料庫，管理員頁的設定會不見）
    provider = config.get("AI_PROVIDER")
    return [provider] if config.get("AI_ENABLED") and provider in PROVIDERS else []


# 查某家 AI 目前設定使用的模型名稱
# 讀寫的資料表：系統設定
# 功能 A-11、A-16、A-18、C-06｜共用程式
def model(name):
    if name == "gemini":
        fallback = current_app.config.get("GEMINI_MODEL") or PROVIDERS[name]["default_model"]
    else:  # Ollama 預設 qwen3.5:9b（12-14 用 26 題簡章比：它對 22、qwen2.5:14b 對 15，也比較快）
        fallback = (current_app.config.get("AI_OLLAMA_MODEL") if name == "ollama" else None) or PROVIDERS[name]["default_model"]
    return _setting(MODEL_KEY.format(name)) or fallback


# 功能 A-07、A-11、A-16、A-30、C-06、F-28、S-06、S-26、S-39、S-40、S-53、S-66｜共用程式
# 功能 S-67、S-69、T-02、T-12、T-18、T-23｜共用程式
def has_key(name):
    env = PROVIDERS[name]["key_env"]
    return True if env is None else bool(current_app.config.get(env))


# 讀寫的資料表：系統設定
# 功能 A-11｜共用程式
def status():
    """給管理員頁看的：每家 AI 的啟用、順序、模型、金鑰有沒有設定。"""
    enabled = order()
    rows = []
    for name in enabled + [n for n in PROVIDERS if n not in enabled]:
        rows.append({"name": name, **PROVIDERS[name], "enabled": name in enabled, "model": model(name),
                     "has_key": has_key(name)})
    return rows


# 儲存管理員設定的 AI 使用順序與模型
# 讀寫的資料表：操作稽核紀錄、系統設定
# 功能 A-11｜共用程式
def save(actor, enabled_in_order, models):
    names = [name for name in enabled_in_order if name in PROVIDERS]
    _set(ORDER_KEY, ",".join(dict.fromkeys(names)), actor)
    for name, value in models.items():
        value = (value or "").strip()[:100]
        if name in PROVIDERS and value:
            _set(MODEL_KEY.format(name), value, actor)
    from app.services import audit_service
    audit_service.record(actor, "ai.settings", detail={"order": names})
    db.session.commit()


MODEL_NAME = re.compile(r"[A-Za-z0-9._:/\-]+")
BAD_MODEL_NAME = "模型名稱只能有英文字母、數字和 . _ : / -（例如 gemini-2.5-flash），不能有中文或空白。"


# 讀寫的資料表：操作稽核紀錄、系統設定
# 功能 A-18｜共用程式
def save_models(actor, models):
    """只改模型（「AI 模型設定」頁用）；有變動的才寫一筆操作紀錄，記下從哪個模型改成哪個。呼叫端不用另外 commit。
    12-02：模型名稱打中文、空白原本照存，之後呼叫 AI 全部失敗；不合格丟 ValueError，什麼都不存。"""
    if any((value or "").strip() and not MODEL_NAME.fullmatch((value or "").strip()[:100]) for value in models.values()):
        raise ValueError(BAD_MODEL_NAME)
    changes = {}
    for name, value in models.items():
        value = (value or "").strip()[:100]
        if name in PROVIDERS and value and value != model(name):
            changes[name] = {"from": model(name), "to": value}
            _set(MODEL_KEY.format(name), value, actor)
    if changes:
        from app.services import audit_service
        audit_service.record(actor, "ai.model", detail={"changes": changes})
    db.session.commit()
    return changes


# 讀寫的資料表：系統設定
# 功能 A-07、C-06、S-06、S-26、S-39、S-40、S-53、S-66、T-02、T-12、T-18｜共用程式
def require(feature):
    """功能被管理員關閉就丟 AIUnavailable（呼叫端都已有「AI 不能用」的替代做法）。"""
    from app.services import ai_catalog
    if not ai_catalog.enabled(feature):
        raise AIUnavailable(DISABLED)


# 讀寫的資料表：系統設定
# 功能 A-11｜共用程式
def check_connections(opener=None):
    """「檢查連線（不花額度）」按鈕（11-30 使用者：報告當天切換後要能確認，又不要浪費 Gemini 額度）。
    只對啟用中的 AI 做「查詢」，絕不產生內容：
    - Gemini：查模型資訊（GET models/{模型}），能確認金鑰有效、模型名稱正確；不會用到 token，也不會扣錢。
      查不出預付餘額，餘額要到 AI Studio 看。
    - 本機 Ollama：查已下載的模型清單（GET /api/tags），看設定的模型在不在。
    - 其他家：只看 .env 有沒有金鑰，不連線。
    回傳 [{name, label, ok, message}]，照目前的使用順序。"""
    opener = opener or urllib.request.urlopen
    rows = []
    for name in order():
        label, ok, message = PROVIDERS[name]["label"], False, ""
        try:
            if not has_key(name):
                message = f"沒有設定金鑰（{PROVIDERS[name]['key_env']}），不會被使用"
            elif name == "gemini":
                request = urllib.request.Request(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model(name)}",
                    headers={"x-goog-api-key": current_app.config.get("AI_API_KEY", "")}, method="GET")
                with closing(opener(request, timeout=15)) as response:
                    response.read()
                ok, message = True, f"金鑰有效、模型 {model(name)} 可以用（只查模型資訊，沒有產生內容，不花額度）。餘額請到 AI Studio 看"
            elif name == "ollama":
                base = (current_app.config.get("OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
                with closing(opener(urllib.request.Request(f"{base}/api/tags", method="GET"), timeout=5)) as response:
                    names = {item.get("name") for item in json.loads(response.read() or b"{}").get("models", [])}
                wanted = model(name)
                ok = wanted in names
                message = f"本機 Ollama 可以用，模型 {wanted} 已下載" if ok else f"本機 Ollama 有開，但找不到模型 {wanted}"
            else:
                ok, message = True, "已設定金鑰（這一家不做連線檢查）"
        except urllib.error.HTTPError as error:
            message = {400: "金鑰無效或格式不對", 401: "金鑰無效", 403: "金鑰沒有權限",
                       404: f"找不到模型 {model(name)}，請到 AI 模型設定檢查名稱"}.get(error.code, f"連線失敗（HTTP {error.code}）")
        except (urllib.error.URLError, OSError, ValueError):
            message = "連不上（網路或服務沒開）"
        rows.append({"name": name, "label": label, "ok": ok, "message": message})
    return rows


# 讀寫的資料表：系統設定
# 功能 A-07、C-06、F-28、S-06、S-53、S-66、S-67、S-69、T-23｜共用程式
def ready(feature=None):
    """至少有一家 AI 可以試（Ollama 實際能不能用要呼叫才知道）。feature：功能代號，該功能被管理員關閉就回傳 False。"""
    if feature:
        from app.services import ai_catalog
        if not ai_catalog.enabled(feature):
            return False
    return any(has_key(name) for name in order())


# ---------- 文件轉文字（AI 不讀圖片） ----------

def _ocr_engine():
    engine = current_app.config.get("OCR_ENGINE")
    if engine is None or not hasattr(engine, "recognize_text"):
        raise AIUnavailable("這份文件需要先用系統 OCR 辨識成文字，但 OCR 還沒設定，請到「OCR 辨識設定」開啟。")
    return engine


def _ocr_pages(path):
    from app.services.ocr_pipeline import load_document_pages
    engine = _ocr_engine()
    texts = []
    with tempfile.TemporaryDirectory() as folder:
        for index, page in enumerate(load_document_pages(path)):
            image = Path(folder) / f"page-{index}.png"
            page.save(image)
            texts.append(engine.recognize_text(str(image)) or "")
    return "\n".join(texts)


# 功能 A-07、C-06、S-06、S-26、S-39、S-40、S-53、S-66、S-69、T-02、T-12、T-18｜共用程式
def document_text(path, page_marks=False):
    """文件 → 文字。PDF 有文字層就直接用，沒有（掃描檔）或是圖片就交給系統 OCR。

    page_marks=True：每頁開頭加「【PDF 第 N 頁】」，AI 才知道內容在第幾頁（12-13 實測：沒標時頁碼是猜的）。"""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        import pypdfium2 as pdfium
        try:
            with closing(pdfium.PdfDocument(str(path))) as pdf:
                pages = [pdf[i].get_textpage().get_text_bounded() for i in range(len(pdf))]
        except Exception:
            raise RuntimeError("PDF 無法讀取，請確認檔案完整且未加密。") from None
        if len("".join("".join(pages).split())) >= MIN_TEXT:
            if page_marks:
                pages = [f"【PDF 第 {number} 頁】\n{text}" for number, text in enumerate(pages, start=1)]
            return "\n".join(pages)
        return _ocr_pages(path)
    if suffix in IMAGE_SUFFIXES:
        return _ocr_pages(path)
    if suffix in {".html", ".htm"}:
        from app.services.admission_agent_service import _html_to_text
        return _html_to_text(path.read_bytes())
    return path.read_text(encoding="utf-8", errors="replace")


# ---------- 各家 AI（都只收文字） ----------

def _post_json(url, payload, headers, timeout=180):
    request = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                     headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 429:
            raise AIUnavailable("額度用完或請求太頻繁") from None
        if error.code in (401, 403):
            raise AIUnavailable("金鑰無效或沒有權限") from None
        raise AIUnavailable(f"服務回應錯誤（{error.code}）") from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise AIUnavailable("連不上") from None


def _parse_json(text):
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"):] if "{" in text else text
    start, end = text.find("{"), text.rfind("}")
    try:
        return json.loads(text[start:end + 1])
    except (ValueError, TypeError):
        raise AIUnavailable("回傳的不是 JSON") from None


def _schema_lower(value):
    if isinstance(value, dict):
        return {k: v.lower() if k == "type" and isinstance(v, str) else _schema_lower(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_schema_lower(item) for item in value]
    return value


def _json_instruction(schema):
    return ("請只回傳一個 JSON 物件，不要加說明文字或 Markdown，格式要符合這個 JSON Schema：\n"
            + json.dumps(_schema_lower(schema), ensure_ascii=False))


def _call_gemini(prompt, schema):
    from app.services import gemini_client
    # 由管理員的 AI 設定決定要不要用，所以直接帶 .env 的金鑰（不看 AI_ENABLED）
    return gemini_client.generate_json(prompt, schema, api_key=current_app.config.get("AI_API_KEY"),
                                       model=model("gemini"))


def _call_openai(prompt, schema):
    config = current_app.config
    base = (config.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
    result = _post_json(f"{base}/chat/completions", {
        "model": model("openai"), "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": _json_instruction(schema)}, {"role": "user", "content": prompt}],
    }, {"Authorization": f"Bearer {config.get('OPENAI_API_KEY')}"})
    try:
        return _parse_json(result["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError):
        raise AIUnavailable("回傳格式不對") from None


def _call_anthropic(prompt, schema):
    result = _post_json("https://api.anthropic.com/v1/messages", {
        "model": model("anthropic"), "max_tokens": 8192, "system": _json_instruction(schema),
        "messages": [{"role": "user", "content": prompt}],
    }, {"x-api-key": current_app.config.get("ANTHROPIC_API_KEY") or "", "anthropic-version": "2023-06-01"})
    try:
        return _parse_json("".join(block.get("text", "") for block in result["content"]))
    except (KeyError, TypeError):
        raise AIUnavailable("回傳格式不對") from None


def _call_ollama(prompt, schema):
    from app.services import generation_progress as progress
    url = (current_app.config.get("OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
    watched = progress.active()   # 有學生在看「AI 寫自傳」的進度：請本機 AI 邊寫邊送，每寫完一段記一筆
    payload = {
        "model": model("ollama"), "stream": watched, "format": _schema_lower(schema),
        "think": False,     # 新模型（qwen3.5、gemma4）預設會先長篇思考再回答，關掉才快；舊模型會忽略這個設定
        # num_ctx 沒給的話，太長的內容會被默默切掉；只用三種大小，Ollama 才不會每次換大小就重新載入模型
        "options": {"temperature": 0.2, "num_ctx": next(size for size in (4096, 8192, 16384) if len(prompt) + 2000 <= size or size == 16384),
                    "num_predict": 4000,
                    # 整批跑的時候可以限制 CPU 執行緒，電腦才不會卡（OLLAMA_THREADS，沒設就由 Ollama 決定）
                    **({"num_thread": int(current_app.config["OLLAMA_THREADS"])} if current_app.config.get("OLLAMA_THREADS") else {})},
        "messages": [{"role": "user", "content": prompt}],
    }
    if watched:
        return _stream_ollama(f"{url}/api/chat", payload, progress)
    result = _post_json(f"{url}/api/chat", payload, {}, timeout=600)
    try:
        return _parse_json(result["message"]["content"])
    except (KeyError, TypeError):
        raise AIUnavailable("回傳格式不對") from None


def _stream_ollama(url, payload, progress):
    from app.services.ollama_client import read_stream
    request = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
    progress.streaming_started()
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            text = read_stream(response, progress.paragraph, progress.chars)
        return _parse_json(text)
    except AIUnavailable:
        progress.rewind()
        raise
    except urllib.error.HTTPError as error:
        progress.rewind()
        raise AIUnavailable(f"服務回應錯誤（{error.code}）") from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, TypeError):
        progress.rewind()
        raise AIUnavailable("連不上") from None


BRIDGE_DIR = r"D:\democase\ai\logs\gpt-bridge"
BRIDGE_TIMEOUT = 150   # 秒：等 ChatGPT 回覆的上限，逾時就換下一家（Ollama 等）
BRIDGE_LOCK_STALE = 240


def _call_chatgpt(prompt, schema):
    """ChatGPT 桌面版橋接（簡單版，2026-11-21）：把提示（已去識別化）丟進收件匣，電腦上的 gpt_watch.ps1 會貼到 ChatGPT，
    使用者按一下複製回覆，看門狗把回覆存成 outbox 資料夾的「編號.reply.txt」，這裡讀回來。一次只處理一個請求；
    逾時或忙碌就丟 AIUnavailable，由 generate_json 換下一家。不用 API、不花錢，但很慢，只適合示範。"""
    import secrets
    import time
    base = Path(current_app.config.get("GPT_BRIDGE_DIR") or BRIDGE_DIR)
    timeout = int(current_app.config.get("GPT_BRIDGE_TIMEOUT") or BRIDGE_TIMEOUT)
    for folder in ("inbox", "sent", "outbox"):
        (base / folder).mkdir(parents=True, exist_ok=True)
    lock = base / "busy.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime < BRIDGE_LOCK_STALE:
        raise AIUnavailable("橋接忙碌中（一次只處理一個）")
    request_id = f"req-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}"
    lock.write_text(request_id, encoding="utf-8")
    inbox, reply = base / "inbox" / f"{request_id}.md", base / "outbox" / f"{request_id}.reply.txt"
    try:
        text = "\n".join([f"# 任務 {request_id}", "你是資管科學習歷程系統的 AI 小幫手。請全程使用正體中文，不要加說明文字。", "",
                          prompt, "", _json_instruction(schema), ""])
        inbox.write_text(text, encoding="utf-8")
        deadline = time.time() + timeout
        while time.time() < deadline:
            if reply.exists():
                time.sleep(0.3)
                return _parse_json(reply.read_text(encoding="utf-8-sig"))
            time.sleep(1)
        raise AIUnavailable(f"等了 {timeout} 秒 ChatGPT 沒有回覆（看門狗沒開、ChatGPT 沒停在新對話，或你還沒複製回覆）")
    finally:
        for path in (lock, inbox):
            try:
                path.unlink()
            except OSError:
                pass


CALLERS = {"gemini": _call_gemini, "openai": _call_openai, "anthropic": _call_anthropic, "ollama": _call_ollama,
           "chatgpt": _call_chatgpt}


# ---------- 用量：每個功能呼叫了幾次 AI、送出多少字、等了多久（2026-12-23） ----------
# 只記在記憶體，系統重開就歸零；要留下來的人（例如派工）自己在開始和結束時各讀一次，把差額存進自己的紀錄。
# 記的是「送出去的字數」，不是 token：各家 AI 算 token 的方法不一樣，這裡不猜。
_usage_lock = threading.Lock()
_usage = {}
_hint = threading.local()


class counting_as:
    """這一段程式裡沒有寫 feature 的 generate_json，用量記在這個功能底下。"""

    def __init__(self, feature):
        self.feature = feature

    def __enter__(self):
        self.before, _hint.feature = getattr(_hint, "feature", None), self.feature

    def __exit__(self, *_):
        _hint.feature = self.before


def record_use(feature, provider, chars, seconds, ok):
    with _usage_lock:
        row = _usage.setdefault(feature or "", {"calls": 0, "failed": 0, "chars": 0, "seconds": 0.0, "providers": {}})
        row["calls"] += 1
        row["failed"] += 0 if ok else 1
        row["chars"] += chars
        row["seconds"] += seconds
        row["providers"][provider] = row["providers"].get(provider, 0) + 1


def usage(features):
    """這幾個功能從系統啟動到現在的用量加總。"""
    total = {"calls": 0, "failed": 0, "chars": 0, "seconds": 0.0, "providers": {}}
    with _usage_lock:
        for feature in features:
            row = _usage.get(feature)
            if not row:
                continue
            for name in ("calls", "failed", "chars", "seconds"):
                total[name] += row[name]
            for provider, count in row["providers"].items():
                total["providers"][provider] = total["providers"].get(provider, 0) + count
    return total


def usage_since(before, features):
    """從 before（之前讀的 usage()）到現在多了多少。"""
    now = usage(features)
    providers = {name: count - before["providers"].get(name, 0) for name, count in now["providers"].items()}
    return {"calls": now["calls"] - before["calls"], "failed": now["failed"] - before["failed"],
            "chars": now["chars"] - before["chars"], "seconds": round(now["seconds"] - before["seconds"], 1),
            "providers": {name: count for name, count in providers.items() if count}}


# 讀寫的資料表：系統設定
# 功能 A-07、C-06、S-06、S-26、S-39、S-40、S-53、S-66、S-69、T-02、T-12、T-18｜共用程式
def generate_json(prompt, schema, documents=(), known=(), callers=None, feature=None):
    """依順序試每一家 AI，回傳 (結果, 用的是哪一家)。全部失敗丟 AIUnavailable，訊息列出每家的原因。

    documents：本機檔案路徑，會轉成文字（圖片走 OCR）並去識別化後接在提示後面；known：要換成代號的個資值。
    """
    if feature:  # 功能被管理員關閉：不送任何資料，呼叫端照「AI 不能用」的替代做法走
        from app.services import ai_catalog
        if not ai_catalog.enabled(feature):
            raise AIUnavailable(DISABLED)
    callers = callers or CALLERS
    parts = [prompt]
    for index, path in enumerate(documents, start=1):
        from app.services import ai_privacy  # 這裡才匯入：ai_privacy 會用到資料表
        parts.append(f"\n\n文件 {index} 內容（已轉成文字並去識別化）：\n"
                     f"{ai_privacy.outbound_document(document_text(path), known)}")
    text = redact("".join(parts), known)
    reasons = []
    for name in order():
        if not has_key(name):
            reasons.append(f"{PROVIDERS[name]['label']}：沒有金鑰")
            continue
        began, counted = time.monotonic(), feature or getattr(_hint, "feature", None)
        try:
            result = callers[name](text, schema)
        except AIUnavailable as error:
            record_use(counted, name, len(text), time.monotonic() - began, False)
            reasons.append(f"{PROVIDERS[name]['label']}：{error}")
            continue
        record_use(counted, name, len(text), time.monotonic() - began, True)
        return result, name
    raise AIUnavailable("所有 AI 都不能用：" + "；".join(reasons) if reasons else "管理員還沒有啟用任何 AI。")
