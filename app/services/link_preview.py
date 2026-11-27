"""雲端連結的嵌入預覽：只認白名單網域，只接受 https，用主機名稱比對而不是搜尋字串。"""
import re
from urllib.parse import urlparse

_GOOGLE_HOSTS = {"drive.google.com"}
_CANVA_HOSTS = {"www.canva.com", "canva.com"}
_ONEDRIVE_EMBED_HOSTS = {"onedrive.live.com"}
_ONEDRIVE_LABEL_HOSTS = {"onedrive.live.com", "1drv.ms"}

_GOOGLE_FILE = re.compile(r"^/file/d/([A-Za-z0-9_-]+)/")
_CANVA_DESIGN = re.compile(r"^/design/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+/view/?$")


def _parse(url):
    try:
        parsed = urlparse((url or "").strip())
        host = (parsed.hostname or "").lower()
    except ValueError:
        return None, ""
    return parsed, host


def embed_url(url: str) -> str | None:
    """能嵌入就回傳嵌入網址，否則回傳 None。"""
    parsed, host = _parse(url)
    if parsed is None or parsed.scheme != "https" or not host:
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
        if "embed" in parsed.path.lower().split("/"):
            return parsed.geturl()
        return None
    return None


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
