"""自傳段落的圖片（2026-11-18 使用者要求：自傳能貼上圖片）。

- 不新增資料表：檔案存在 UPLOAD_FOLDER/autobiography-images/<學生編號>/<32 碼編號>.jpg；
  段落（content_json["paragraphs"][i]["images"]）只記編號。每次儲存都是新的一版，舊版引用的圖不刪。
- 一律用 Pillow 重新壓成 JPEG：去掉 EXIF（含拍攝地點）、擋掉不是圖片的檔案（SVG、偽裝檔）。
- 只有本人與負責該班的導師看得到；圖片不送 AI（AI 只拿段落文字）。
"""

import re
import warnings
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 6 * 1024 * 1024
MAX_PIXELS = 40_000_000
MAX_SIDE = 1600
MAX_PER_PARAGRAPH = 6
ID_PATTERN = re.compile(r"[0-9a-f]{32}")


def _folder(student_id):
    return Path(current_app.config["UPLOAD_FOLDER"]).resolve() / "autobiography-images" / str(int(student_id))


# 功能 F-20、S-09、S-25、S-26、S-53、S-59、S-60、S-63、S-66、S-67、S-69、S-70｜共用程式
# 功能 T-12、T-18、T-19｜共用程式
def image_path(student_id, image_id):
    """編號不合格式或檔案不存在回傳 None（編號進路徑前先驗，擋掉 ../）。"""
    if not isinstance(image_id, str) or not ID_PATTERN.fullmatch(image_id):
        return None
    path = _folder(student_id) / f"{image_id}.jpg"
    return path if path.is_file() else None


def _save_jpeg(student_id, image):
    image_id = uuid4().hex
    folder = _folder(student_id)
    folder.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=folder, prefix=".img.", suffix=".tmp", delete=False) as output:
            temporary = Path(output.name)
        image.save(temporary, "JPEG", quality=85)
        temporary.replace(folder / f"{image_id}.jpg")
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return image_id


# 功能 S-26、S-66｜共用程式
def import_pil(student_id, image):
    """學生上傳過的原始檔（證照照片、成績單掃描）轉成這裡的圖：去 EXIF、縮到最長邊 1600、存成 JPEG。回傳新編號。"""
    converted = ImageOps.exif_transpose(image).convert("RGB")
    try:
        converted.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        return _save_jpeg(student_id, converted)
    finally:
        converted.close()


# 功能 S-66｜共用程式
def rotate_image(student_id, image_id, degrees=90):
    """順時針轉 90 度（學校成績單是橫的，貼進直式 A4 要轉過去）；存成新的一張，原圖保留。回傳 (新編號, 寬, 高)。"""
    path = image_path(student_id, image_id)
    if path is None:
        raise ValueError("找不到這張圖片。")
    with Image.open(path) as source:
        turned = source.convert("RGB").rotate(-(int(degrees) % 360), expand=True)
    try:
        return _save_jpeg(student_id, turned), turned.width, turned.height
    finally:
        turned.close()


# 讀出自傳圖片的寬高
# 功能 S-25、S-26、S-59、S-60、S-66｜共用程式
def size_of(student_id, image_id):
    path = image_path(student_id, image_id)
    if path is None:
        return None
    with Image.open(path) as source:
        return source.size


# 功能 S-66｜共用程式
def save_image(student_id, stream):
    """回傳新圖片編號；看不懂的檔案丟 ValueError（訊息給學生看）。"""
    data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("圖片太大了（上限 6 MB），請先縮小再貼上。")
    try:
        import io
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as source:
                if source.format not in ("PNG", "JPEG", "WEBP", "GIF", "BMP"):
                    raise ValueError("只能貼上 JPG、PNG、WEBP 圖片。")
                if source.width * source.height > MAX_PIXELS:
                    raise ValueError("圖片太大了，請先縮小再貼上。")
                image = ImageOps.exif_transpose(source).convert("RGB")
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise ValueError("圖片太大了，請先縮小再貼上。") from error
    except (UnidentifiedImageError, OSError) as error:
        raise ValueError("看不懂這個檔案，請貼上 JPG 或 PNG 圖片。") from error
    image.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    image_id = uuid4().hex
    folder = _folder(student_id)
    folder.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=folder, prefix=".img.", suffix=".tmp", delete=False) as output:
            temporary = Path(output.name)
        image.save(temporary, "JPEG", quality=85)
        temporary.replace(folder / f"{image_id}.jpg")
    finally:
        image.close()
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return image_id


# 功能 F-20、S-25、T-12｜共用程式
def import_source_once(student_id, key, path, display_name, page=0, rotation=0, portrait=False):
    """把學生自己的原始檔（圖片，或 PDF 第一頁）轉成這裡的圖，同一個來源只轉一次（11-26：實習履歷自動放證照圖）。

    key 是來源代號（例如 "doc:12"、"evidence:5"）；圖的編號由學生編號＋key 固定算出，
    所以重複呼叫拿到同一張，不會每開一次頁面就多一個檔。轉不成圖（壞檔、不支援的格式）回傳 None。
    page：PDF 的第幾頁（0 是第一頁；沒有那一頁回傳 None）；rotation：順時針轉幾度（學生在確認頁選的方向，12-03 成績單掃描圖放進備審）；
    portrait=True：轉完後還是橫的圖，再順時針轉成直的（實習履歷成績單用，12-02）。
    用到 page、rotation、portrait 時，key 要由呼叫端帶進不同的字（頁碼、角度、「直」），才不會拿到別種轉法的舊圖。
    """
    import hashlib
    from contextlib import closing

    image_id = hashlib.sha256(f"{int(student_id)}:{key}".encode()).hexdigest()[:32]
    if image_path(student_id, image_id):
        return image_id
    suffix = Path(display_name or "").suffix.lower().lstrip(".")
    try:
        if suffix in ("png", "jpg", "jpeg", "webp"):
            with Image.open(path) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
        elif suffix == "pdf":
            import pypdfium2 as pdfium
            with closing(pdfium.PdfDocument(str(path))) as pdf:
                if int(page) >= len(pdf):
                    return None
                with closing(pdf[int(page)]) as pdf_page, closing(pdf_page.render(scale=2)) as bitmap:
                    image = bitmap.to_pil().convert("RGB")
        else:
            return None
    except Exception:  # noqa: BLE001  壞檔、缺套件都不要讓頁面壞掉，那一格留空讓學生自己放
        return None
    try:
        if rotation:
            turned = image.rotate(-int(rotation), expand=True)  # Pillow 的 rotate 是逆時針，所以加負號
            image.close()
            image = turned
        if portrait and image.width > image.height:
            image = image.rotate(-90, expand=True)  # 和 rotate_image 同方向：順時針
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        folder = _folder(student_id)
        folder.mkdir(parents=True, exist_ok=True)
        temporary = folder / f".img.{image_id}.tmp"
        image.save(temporary, "JPEG", quality=85)
        temporary.replace(folder / f"{image_id}.jpg")
    finally:
        image.close()
    return image_id


# 功能 S-25、S-59、S-60、S-63、S-66、S-67、T-19｜共用程式
def clean_ids(student_id, ids):
    """只留格式正確、確實是這位學生自己的圖，去重、最多 6 張。"""
    kept = []
    for image_id in ids:
        if image_id not in kept and image_path(student_id, image_id):
            kept.append(image_id)
    return kept[:MAX_PER_PARAGRAPH]
