"""上傳前調整 PDF（2026-12-02 使用者：「成績單能不能在上傳前就調整版面、還有裁切」）。

圖片原本就能在上傳前轉向、裁切（static/js/image-edit.js）；PDF 瀏覽器自己畫不出來，所以由伺服器：
1. render_pages：把每一頁畫成預覽圖給瀏覽器看（不存檔、不留紀錄）。
2. apply：照學生在每一頁選的轉向與裁切框，產生調整後的 PDF 傳回瀏覽器，換掉欄位裡的檔案，再照該頁原本的流程上傳。
用的是已安裝的 PyMuPDF（fitz），沒有新增套件。裁切是設定頁面的顯示範圍（cropbox），辨識與預覽都只看得到框內。
"""
import base64

MAX_PAGES = 20          # 超過就不提供上傳前調整（照原檔上傳，確認頁仍可轉向）
PREVIEW_WIDTH = 900     # 預覽圖寬度（像素）
TURNS = (0, 90, 180, 270)


# 功能 C-19｜共用程式
class PdfEditError(ValueError):
    """給學生看的中文原因。"""


def _open(data):
    import fitz
    if not data or not bytes(data[:1024]).lstrip().startswith(b"%PDF"):
        raise PdfEditError("這個檔案不是 PDF。")
    try:
        doc = fitz.open(stream=bytes(data), filetype="pdf")
    except Exception:
        raise PdfEditError("這份 PDF 打不開，可能已經損壞。") from None
    if doc.needs_pass or doc.is_encrypted:
        doc.close()
        raise PdfEditError("這份 PDF 有設密碼，系統沒辦法調整。")
    if doc.page_count == 0:
        doc.close()
        raise PdfEditError("這份 PDF 沒有任何頁面。")
    if doc.page_count > MAX_PAGES:
        count = doc.page_count
        doc.close()
        raise PdfEditError(f"這份 PDF 有 {count} 頁，超過上傳前調整的上限 {MAX_PAGES} 頁。")
    return doc


# 功能 C-19｜共用程式
def render_pages(data):
    """回傳 [{"src": "data:image/png;base64,...", "w": 寬, "h": 高}]，照頁面目前的方向畫。"""
    import fitz
    doc = _open(data)
    try:
        pages = []
        for page in doc:
            rect = page.rect
            zoom = min(2.0, PREVIEW_WIDTH / max(rect.width, 1))
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            pages.append({"src": "data:image/png;base64," + base64.b64encode(pix.tobytes("png")).decode("ascii"),
                          "w": pix.width, "h": pix.height})
        return pages
    finally:
        doc.close()


def _clean_edits(edits, page_count):
    """檢查瀏覽器送來的設定；格式不對就整份拒絕，不猜。每頁 {"turn": 0/90/180/270, "crop": {x,y,w,h}（0～1）}。"""
    if not isinstance(edits, list) or len(edits) != page_count:
        raise PdfEditError("調整設定和頁數對不上，請重新選檔。")
    cleaned = []
    for edit in edits:
        if not isinstance(edit, dict):
            raise PdfEditError("調整設定格式不對，請重新選檔。")
        turn = edit.get("turn", 0)
        if turn not in TURNS:
            raise PdfEditError("轉向只能是 90 度的倍數。")
        crop = edit.get("crop") or {"x": 0, "y": 0, "w": 1, "h": 1}
        try:
            x, y, w, h = (float(crop[key]) for key in ("x", "y", "w", "h"))
        except (KeyError, TypeError, ValueError):
            raise PdfEditError("裁切範圍格式不對，請重新選檔。") from None
        if not (0 <= x < 1 and 0 <= y < 1 and 0.04 <= w <= 1.0001 and 0.04 <= h <= 1.0001
                and x + w <= 1.0001 and y + h <= 1.0001):
            raise PdfEditError("裁切範圍超出頁面，請重新選檔。")
        cleaned.append({"turn": turn, "crop": (x, y, min(w, 1 - x), min(h, 1 - y))})
    return cleaned


# 功能 C-19｜共用程式
def apply(data, edits):
    """照每頁的轉向與裁切產生新的 PDF（bytes）。裁切框是在「轉好之後看到的畫面」上拉的。"""
    import fitz
    doc = _open(data)
    try:
        for page, edit in zip(doc, _clean_edits(edits, doc.page_count)):
            if edit["turn"]:
                page.set_rotation((page.rotation + edit["turn"]) % 360)
            x, y, w, h = edit["crop"]
            if x > 0.001 or y > 0.001 or w < 0.999 or h < 0.999:
                shown = page.rect                      # 轉好之後看到的大小（左上角是原點）
                box = fitz.Rect(shown.x0 + x * shown.width, shown.y0 + y * shown.height,
                                shown.x0 + (x + w) * shown.width, shown.y0 + (y + h) * shown.height)
                raw = box * page.derotation_matrix     # 換回沒轉之前的頁面座標
                raw.normalize()
                origin = page.cropbox.tl               # 頁面座標的原點是目前顯示範圍的左上角
                raw = fitz.Rect(raw.x0 + origin.x, raw.y0 + origin.y, raw.x1 + origin.x, raw.y1 + origin.y)
                raw = raw & page.mediabox
                if raw.is_empty or raw.width < 10 or raw.height < 10:
                    raise PdfEditError("裁切範圍太小，請把框拉大一點。")
                page.set_cropbox(raw)
        return doc.tobytes(garbage=3, deflate=True)
    finally:
        doc.close()
