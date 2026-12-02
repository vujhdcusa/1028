"""雲端連結的嵌入預覽：只認白名單網域，只接受 https，用主機名稱比對而不是搜尋字串。"""
import re
from urllib.parse import parse_qsl, urlencode, urlparse

_GOOGLE_HOSTS = {"drive.google.com"}
_CANVA_HOSTS = {"www.canva.com", "canva.com"}
_ONEDRIVE_EMBED_HOSTS = {"onedrive.live.com"}
_ONEDRIVE_LABEL_HOSTS = {"onedrive.live.com", "1drv.ms"}

_GOOGLE_FILE = re.compile(r"^/file/d/([A-Za-z0-9_-]+)/")
_CANVA_DESIGN = re.compile(r"^/design/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+/view/?$")


_ONEDRIVE_PARAMS = ("resid", "authkey", "em", "cid")


def _parse(url):
    url = (url or "").strip()
    # 網址裡有控制字元（換行、定位、空字元等）一律不處理
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in url):
        return None, ""
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        parsed.port  # 埠號格式錯誤會丟出 ValueError
    except ValueError:
        return None, ""
    return parsed, host


def embed_url(url: str) -> str | None:
    """能嵌入就回傳嵌入網址，否則回傳 None。"""
    parsed, host = _parse(url)
    if parsed is None or parsed.scheme != "https" or not host:
        return None
    # 帶帳號密碼或埠號的網址不嵌入
    if parsed.username is not None or parsed.password is not None or parsed.port is not None:
        return None
    if host in _GOOGLE_HOSTS:
        match = _GOOGLE_FILE.match(parsed.path)
        if match:
            return f"https://drive.google.com/file/d/{match.group(1)}/preview"
        return None
    if host in _CANVA_HOSTS:
        if _CANVA_DESIGN.match(parsed.path):
            return f"https://{host}{parsed.path.rstrip('/')}?embed"
        return None
    if host in _ONEDRIVE_EMBED_HOSTS:
        if parsed.path != "/embed":
            return None
        # 只留白名單參數，重新組出乾淨網址；fragment 丟掉
        kept = [(k, v) for k, v in parse_qsl(parsed.query) if k in _ONEDRIVE_PARAMS]
        return "https://onedrive.live.com/embed?" + urlencode(kept)
    return None


# 從網址判斷來源網站名稱（顯示在連結旁）
def source_label(url: str) -> str:
    parsed, host = _parse(url)
    if parsed is None:
        return "連結"
    if host in _GOOGLE_HOSTS:
        return "Google 雲端"
    if host in _CANVA_HOSTS:
        return "Canva"
    if host in _ONEDRIVE_LABEL_HOSTS:
        return "OneDrive"
    return "連結"
