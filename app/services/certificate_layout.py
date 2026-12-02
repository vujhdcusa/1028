"""學校格式證明書（2026-11-30 使用者：開證照輔導班擔任 TA 一定要有證明書，格式照學校實際的樣子）。

證明書範本的各種分類（電腦教室維修、證照輔導課助理、服務、課程 TA、其他職務與主任新增的）用學校公文式證明書：直式 A4、白底、標楷體。
  左上校徽＋「康寧學校財團法人康寧大學」→ 置中「{職務}證明書」→ 右側小字字號
  → 內文 → 特此證明 → 資訊管理科＋科章 → 最下面「中 華 民 國 年 月 日」字距拉開 → 驗證碼與驗證網址小字。
活動證明、科學會證明等其他種類照舊用「獎狀」外框（templates/certificate.html 下半段）。

字號：「康商資字第 {民國年3碼}{月2碼}{日2碼}{當天流水號3碼} 號」。不加資料庫欄位：
用核發日與同一天已核准證明書的核准時間、id 排序算流水號；之後才核准的排在後面，所以同一張永遠算出同一個號碼。

核准時用 Pillow 依同一版面畫一張 PNG（A4 比例 1654×2339，約 200 dpi），存成那筆經歷的佐證
（evidence_type="certificate"），「我的檔案」、獎狀頁、備審打包、實習履歷收納匣都會帶到。
"""
import re
from io import BytesIO
from pathlib import Path

from flask import current_app, url_for
from PIL import Image, ImageDraw, ImageFont

from app.services import seal_image

LEGACY_KINDS = ("club", "activity")  # 這兩種照舊用獎狀外框；其他（範本分類）都用學校格式
SCHOOL_NAME = "康寧學校財團法人康寧大學"
NUMBER_PREFIX = "康商資字第"
ISSUER_LINE = "資訊管理科"
EMBLEM = Path(__file__).resolve().parents[1] / "static" / "img" / "ukn-school-emblem.jfif"
FONT_CANDIDATES = (r"C:\Windows\Fonts\kaiu.ttf", "/usr/share/fonts/truetype/arphic/ukai.ttc",
                   r"C:\Windows\Fonts\msjh.ttc")
PAGE = (1654, 2339)  # A4 直式，約 200 dpi


# 功能 F-05、F-07、F-09｜共用程式
def is_school_style(cert):
    return cert.kind not in LEGACY_KINDS


# 功能 F-05、F-07、F-09｜共用程式
def heading(cert):
    """「TA 證明」→「TA 證明書」；科辦把標題改成「電腦教室維修人員證明」也會變成「…證明書」。"""
    title = (cert.title or "").strip() or "證明"
    return title if title.endswith("書") else f"{title}書"


# 讀寫的資料表：電子獎狀
# 功能 F-05、F-07、F-09｜共用程式
def number(cert):
    """字號數字（例如 1151130001）；還沒核准、沒有核發日回傳 None。"""
    from app.models import AwardCertificate

    if cert.status != "approved" or not cert.issued_on or not cert.id:
        return None
    rows = (AwardCertificate.query.filter_by(status="approved", issued_on=cert.issued_on)
            .with_entities(AwardCertificate.id, AwardCertificate.reviewed_at).all())
    order = sorted(rows, key=lambda row: (row.reviewed_at is not None, row.reviewed_at or 0, row.id))
    ids = [row.id for row in order]
    seq = ids.index(cert.id) + 1 if cert.id in ids else len(ids) + 1
    day = cert.issued_on
    return f"{day.year - 1911:03d}{day.month:02d}{day.day:02d}{seq:03d}"


# 功能 F-05、F-07、F-09｜共用程式
def body_text(cert):
    """內文；舊資料結尾的「特此證明。」拿掉（版面另外有一行「特此證明」）。"""
    text = (cert.body or "").strip()
    text = re.sub(r"[，,]?\s*特此證明[。.]?\s*$", "。", text)
    return text.replace("。。", "。")


# 功能 F-05、F-07、F-09｜共用程式
def date_tokens(day):
    """「中 華 民 國 114 年 01 月 31 日」拆成一格一格，畫面上平均分散。"""
    return ["中", "華", "民", "國", str(day.year - 1911), "年", f"{day.month:02d}", "月", f"{day.day:02d}", "日"]


# 功能 F-05、F-07、F-09｜共用程式
def verify_link(cert):
    try:
        base = url_for("certificate.verify", _external=True)
    except RuntimeError:  # 沒有網址環境（例如示範資料腳本）
        base = "/verify"
    return f"{base}?code={cert.verify_code}" if cert.verify_code else base


# 整理電子獎狀上要印的欄位（姓名、事由、日期、驗證碼）
# 讀寫的資料表：電子獎狀
# 功能 F-05、F-07、F-09｜共用程式
def fields(cert, today=None):
    from datetime import date

    approved = cert.status == "approved"
    num = number(cert)
    return {
        "school": is_school_style(cert),
        "school_name": SCHOOL_NAME,
        "heading": heading(cert),
        "number": f"{NUMBER_PREFIX} {num} 號" if num else "字號（核准後產生）",
        "body": body_text(cert),
        "issuer": ISSUER_LINE,
        "date": date_tokens(cert.issued_on or today or date.today()),
        "seal": approved and seal_image.has_seal(),
        "verify_code": cert.verify_code if approved else None,
        "verify_url": verify_link(cert) if approved else "",
    }


# ---------- Pillow 畫圖（版面與 HTML 一致） ----------

def _font(size):
    for candidate in FONT_CANDIDATES:
        if Path(candidate).is_file():
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def _tokens(text):
    """英數字串不拆開，其他一個字一格。"""
    return re.findall(r"[A-Za-z0-9]+|\s+|.", text)


NO_LINE_START = set("，。、；：」』）！？》〉,.;:)!?")


def _wrap(draw, text, font, width, first_indent=0):
    """一行一行切開；first_indent 是第一行左邊空出的寬度（縮兩字）。"""
    lines, line = [], []
    for token in _tokens(text):
        limit = width - (first_indent if not lines else 0)
        trial = "".join(line) + token
        if line and draw.textlength(trial, font=font) > limit and token not in NO_LINE_START:
            lines.append(line)
            line = [] if token.isspace() else [token]
        else:
            line.append(token)
    if line:
        lines.append(line)
    return lines


def _draw_justified(draw, tokens, x, y, width, font, fill, justify):
    """把一行的字平均分散到整行寬（和學校範本一樣左右對齊）；最後一行不分散。"""
    widths = [draw.textlength(token, font=font) for token in tokens]
    gap = (width - sum(widths)) / (len(tokens) - 1) if justify and len(tokens) > 1 else 0
    gap = max(gap, 0)
    for token, w in zip(tokens, widths):
        draw.text((x, y), token, font=font, fill=fill)
        x += w + gap


# 讀寫的資料表：電子獎狀
# 功能 F-05、F-07、F-09｜共用程式
def render_png(cert):
    """依學校格式畫成 PNG 位元組（1654×2339）。"""
    data = fields(cert)
    width, height = PAGE
    page = Image.new("RGB", PAGE, "white")
    draw = ImageDraw.Draw(page)
    ink = (20, 20, 20)
    left, right = int(width * 0.09), int(width * 0.92)
    text_width = right - left

    # 校徽＋校名
    head_y = int(height * 0.115)
    emblem_h = int(height * 0.085)
    try:
        with Image.open(EMBLEM) as emblem:
            emblem = emblem.convert("RGB")
            emblem.thumbnail((emblem_h, emblem_h), Image.LANCZOS)
            page.paste(emblem, (left, head_y))
            emblem_w = emblem.width
    except OSError:
        emblem_w = 0
    school_font = _font(74)
    school_x = left + emblem_w + 28
    _draw_justified(draw, list(data["school_name"]), school_x, head_y + emblem_h // 2 - 40,
                    right - school_x, school_font, ink, True)

    # 標題（標楷體沒有粗體，用描邊加粗）
    title_font = _font(70)
    title_y = int(height * 0.215)
    title_w = draw.textlength(data["heading"], font=title_font) + 12 * (len(data["heading"]) - 1)
    x = (width - title_w) / 2
    for ch in data["heading"]:
        draw.text((x, title_y), ch, font=title_font, fill=ink, stroke_width=2, stroke_fill=ink)
        x += draw.textlength(ch, font=title_font) + 12

    # 字號（右側小字）
    number_font = _font(30)
    number_y = int(height * 0.29)
    draw.text((right - draw.textlength(data["number"], font=number_font), number_y), data["number"],
              font=number_font, fill=ink)

    # 內文：第一行縮兩字，左右對齊
    body_font = _font(62)
    line_h = 158
    y = int(height * 0.33)
    indent = draw.textlength("　　", font=body_font)
    lines = _wrap(draw, data["body"], body_font, text_width, first_indent=indent)
    for index, tokens in enumerate(lines):
        start = left + (indent if index == 0 else 0)
        last = index == len(lines) - 1
        _draw_justified(draw, tokens, start, y, right - start, body_font, ink, not last)
        y += line_h
    draw.text((left, y), "特此證明", font=body_font, fill=ink)
    y += line_h
    _draw_justified(draw, list(data["issuer"]), left, y, int(text_width * 0.28), body_font, ink, True)
    if data["seal"]:
        with Image.open(seal_image.seal_path()) as seal:
            seal = seal.convert("RGBA")
            seal.thumbnail((int(width * 0.25), int(width * 0.25)), Image.LANCZOS)
            seal_x = left + int(text_width * 0.31)
            seal_y = y + 31 - seal.height // 2
            page.paste(seal, (seal_x, seal_y), seal)

    # 日期：平均分散在整行
    date_font = _font(66)
    _draw_justified(draw, data["date"], left, int(height * 0.905), text_width, date_font, ink, True)

    # 驗證碼與網址（頁面最下方小字）
    small = _font(24)
    if data["verify_code"]:
        note = f"驗證碼：{data['verify_code']}　驗證網址：{data['verify_url']}"
    else:
        note = "預覽（尚未核准，沒有驗證碼）"
    draw.text((left, int(height * 0.965)), note, font=small, fill=(90, 90, 90))

    out = BytesIO()
    page.save(out, "PNG", compress_level=6)
    return out.getvalue()


# 讀寫的資料表：電子獎狀
# 功能 F-05、F-07、F-09｜共用程式
def evidence_name(cert):
    num = number(cert) or str(cert.id)
    return f"{heading(cert).replace(' ', '')}_{num}.png"


# 讀寫的資料表：電子獎狀、成果佐證、使用者帳號
# 功能 F-05、F-07、F-09｜共用程式
def save_as_evidence(cert):
    """核准後把證明書圖片存成那筆經歷的佐證（已經有就不重做）。只做學校格式的種類。
    存檔走 storage_service：雲端有連線照既有規則存到 Google 雲端硬碟，沒有就存本機。"""
    from app.extensions import db
    from app.models import PortfolioEvidence
    from app.services import storage_service

    if cert.status != "approved" or not is_school_style(cert) or not cert.portfolio_id:
        return None
    existing = PortfolioEvidence.query.filter_by(portfolio_id=cert.portfolio_id, evidence_type="certificate",
                                                 deleted_at=None).first()
    if existing:
        return existing
    name = evidence_name(cert)
    location = storage_service.save(render_png(cert), owner_id=cert.student_id, folder="", filename=name)
    evidence = PortfolioEvidence(portfolio_id=cert.portfolio_id, evidence_type="certificate",
                                 display_name=name, file_path=location)
    db.session.add(evidence)
    db.session.flush()
    return evidence


# 讀寫的資料表：電子獎狀、成果佐證、使用者帳號
# 功能 F-05、F-07、F-09｜共用程式
def save_as_evidence_safely(cert):
    """核准流程用：畫圖或存檔失敗只記錄，不讓核准失敗（學生仍可在證明書頁列印）。"""
    try:
        return save_as_evidence(cert)
    except Exception:  # noqa: BLE001
        current_app.logger.exception("證明書圖片存成佐證失敗（證明書 %s）", cert.id)
        return None
