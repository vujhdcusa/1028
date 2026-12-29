"""自傳使用的本機 Ollama JSON 介面。"""
import json
import urllib.error
import urllib.request

from flask import current_app

from app.services.gemini_client import AIUnavailable


def _json_schema(value):
    if isinstance(value, dict):
        return {key: item.lower() if key == "type" and isinstance(item, str) else _json_schema(item)
                for key, item in value.items()}
    if isinstance(value, list):
        return [_json_schema(item) for item in value]
    return value


def _request(prompt, schema, stream):
    payload = {"model": current_app.config.get("OLLAMA_MODEL", "qwen2.5-coder:7b"),
               "messages": [{"role": "user", "content": prompt}], "stream": stream,
               "think": False,  # 12-22 實測：qwen3.5 預設先長篇思考，正文會是空的；關掉才有內容，舊模型會忽略
               "format": _json_schema(schema), "options": {"temperature": 0.4}}
    base = (current_app.config.get("OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
    return urllib.request.Request(base + "/api/chat", data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                  headers={"Content-Type": "application/json"}, method="POST")


def _checked(text):
    content = json.loads(text)
    if not isinstance(content, dict) or not isinstance(content.get("paragraphs"), list):
        raise ValueError("invalid response")
    if any(not isinstance(p, dict) or not isinstance(p.get("title"), str)
           or not isinstance(p.get("text"), str) or not isinstance(p.get("sources"), list)
           or any(not isinstance(s, str) for s in p["sources"]) for p in content["paragraphs"]):
        raise ValueError("invalid paragraph")
    return content


_FAILED = "Ollama 無法產生草稿，請確認本機服務與模型已啟動後再試。"


# 請本機 AI（Ollama）依格式產生資料
# 功能 S-53、S-66、S-69｜共用程式
def generate_json(prompt, schema, opener=None):
    opener = opener or urllib.request.urlopen
    try:
        with opener(_request(prompt, schema, False), timeout=180) as response:
            result = json.loads(response.read().decode("utf-8"))
        return _checked(result["message"]["content"])
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, TypeError):
        raise AIUnavailable(_FAILED) from None


class ParagraphScanner:
    """AI 的回覆是一個字一個字送來的 JSON；這裡邊收邊找「哪一段已經寫完」。

    回覆長這樣：{"paragraphs": [{"title": …, "text": …, "sources": […]}, {…}]}
    每一段是第二層的 {…}；看到第二層的 } 就代表那一段寫完了。字串裡面的 { } 不算。
    """

    def __init__(self):
        self.text = ""
        self._depth = 0
        self._in_string = False
        self._escaped = False
        self._start = None

    def feed(self, chunk):
        """收一小塊文字，回傳這一塊裡剛寫完的段落（通常是 0 或 1 段）。"""
        closed = []
        offset = len(self.text)
        self.text += chunk
        for index, char in enumerate(chunk, offset):
            if self._in_string:
                if self._escaped:
                    self._escaped = False
                elif char == "\\":
                    self._escaped = True
                elif char == '"':
                    self._in_string = False
            elif char == '"':
                self._in_string = True
            elif char == "{":
                self._depth += 1
                if self._depth == 2:
                    self._start = index
            elif char == "}":
                if self._depth == 2 and self._start is not None:
                    try:
                        item = json.loads(self.text[self._start:index + 1])
                    except ValueError:
                        item = None
                    if isinstance(item, dict) and isinstance(item.get("text"), str):
                        closed.append(item)
                    self._start = None
                self._depth -= 1
        return closed


# 和 generate_json 一樣，但 AI 邊寫邊回報：每寫完一段呼叫 on_paragraph(標題, 字數)，每收到字呼叫 on_chars(目前總字數)
# 功能 S-67｜共用程式
def read_stream(response, on_paragraph=None, on_chars=None):
    """讀 Ollama 邊寫邊送的回覆（一行一小塊），每寫完一段就回報；回傳整份文字。ai_gateway 也用這個。"""
    scanner = ParagraphScanner()
    for line in response:
        line = line.strip()
        if not line:
            continue
        part = json.loads(line.decode("utf-8") if isinstance(line, bytes) else line)
        if part.get("error"):
            raise ValueError("ollama error")
        chunk = (part.get("message") or {}).get("content") or ""
        if chunk:
            for item in scanner.feed(chunk):
                if on_paragraph:
                    on_paragraph(str(item.get("title", "")), len(str(item.get("text", "")).strip()))
            if on_chars:
                on_chars(len(scanner.text))
        if part.get("done"):
            break
    return scanner.text


def generate_json_stream(prompt, schema, on_paragraph=None, on_chars=None, opener=None):
    opener = opener or urllib.request.urlopen
    try:
        with opener(_request(prompt, schema, True), timeout=180) as response:
            text = read_stream(response, on_paragraph, on_chars)
        return _checked(text)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, TypeError, AttributeError):
        raise AIUnavailable(_FAILED) from None
