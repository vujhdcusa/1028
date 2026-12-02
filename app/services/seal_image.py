"""科章圖片（2026-11-30）：去背、存放位置、管理員上傳。

- 系統只讀一個位置：設定 CERT_SEAL_PATH，沒設就是 instance/seals/dept-seal.png（instance/ 不進版本控制）。
- 有檔案才在證明書上蓋章；沒有就只顯示驗證碼。測試用程式產生的假章，不用真章。
- 科章是學校真實印章：2026-11-30 使用者確認專題可使用科章（11-12 錄音曾提到要問科長）；檔案只放 instance、不提交、不推送。
- 照片（沒有透明背景）會自動去背：藍色筆畫保留、白紙與紙紋變透明、裁掉四周空白。
"""
from io import BytesIO
from pathlib import Path

from flask import current_app
from PIL import Image, ImageChops, ImageFilter

INK = (30, 80, 190)  # 印泥藍
LOW, HIGH = 24, 60   # 藍色程度低於 LOW 全透明、高於 HIGH 全不透明
MAX_SIDE = 1200      # 輸出最長邊
MAX_UPLOAD = 8 * 1024 * 1024


# 科章圖片的位置
# 功能 A-01、A-12、A-13、C-08、F-05、F-07、F-09｜共用程式
def seal_path():
    configured = current_app.config.get("CERT_SEAL_PATH")
    return Path(configured) if configured else Path(current_app.instance_path) / "seals" / "dept-seal.png"


# 有沒有放科章圖片
# 功能 A-01、A-12、A-13、C-08、F-05、F-07、F-09｜共用程式
def has_seal():
    try:
        return seal_path().is_file()
    except OSError:
        return False


# 功能 A-01｜共用程式
def remove_background(image):
    """藍色印章照片 → 透明背景 PNG（RGBA）。找不到藍色筆畫丟 ValueError。"""
    image = image.convert("RGB")
    image.thumbnail((2000, 2000))
    r, g, b = image.split()
    # 藍色程度 = B - (R+G)/2（負數當 0），再用對照表換成透明度
    level = ImageChops.subtract(b, ImageChops.add(r, g, scale=2))
    span = HIGH - LOW
    alpha = level.point([0 if v <= LOW else 255 if v >= HIGH else int((v - LOW) * 255 / span) for v in range(256)])
    alpha = alpha.filter(ImageFilter.MedianFilter(3))  # 去掉紙紋零星雜點
    box = alpha.point(lambda v: 255 if v > 60 else 0).getbbox()
    if not box:
        raise ValueError("找不到藍色印章筆畫，請拍白紙上的藍色印章。")
    margin = 12
    box = (max(box[0] - margin, 0), max(box[1] - margin, 0),
           min(box[2] + margin, image.width), min(box[3] + margin, image.height))
    seal = Image.new("RGBA", image.size, INK + (0,))
    seal.putalpha(alpha)
    seal = seal.crop(box)
    seal.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    return seal


def _has_transparency(image):
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        return image.convert("RGBA").getchannel("A").getextrema()[0] < 250
    return False


# 功能 A-01｜共用程式
def prepare(data):
    """上傳的位元組 → 要存的 RGBA 圖。已經是透明 PNG 就照用（只縮小）；照片自動去背。"""
    if len(data) > MAX_UPLOAD:
        raise ValueError("檔案超過 8 MB，請縮小後再上傳。")
    try:
        with Image.open(BytesIO(data)) as source:
            source.load()
            if _has_transparency(source):
                seal = source.convert("RGBA")
                seal.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
                return seal
            return remove_background(source)
    except ValueError:
        raise
    except Exception as error:  # noqa: BLE001  不是圖片、壞檔
        raise ValueError("讀不到這張圖片，請上傳 PNG 或 JPG。") from error


# 功能 A-01｜共用程式
def save(data):
    """存成科章（覆蓋舊的）；回傳 (寬, 高)。呼叫端負責寫操作紀錄。"""
    seal = prepare(data)
    path = seal_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    seal.save(path, "PNG", optimize=True)
    return seal.size


def make_from_file(source, output):
    """scripts/make_seal_png.py 用：照片檔 → 透明 PNG 檔。"""
    with Image.open(source) as image:
        seal = remove_background(image)
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    seal.save(output, "PNG", optimize=True)
    return seal.size
