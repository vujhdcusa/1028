"""Local, geometry-first OCR. Raw evidence is separate from editable fields."""
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path
import re
import unicodedata
from statistics import median

from PIL import Image, ImageOps

from app.services.course_name_correction import apply_name_correction
from app.services.course_review_presentation import split_makeup_marker

MAX_PAGES = 10
MAX_PAGE_PIXELS = 25_000_000
PDF_DPI = 300
FIELDS = ("course_name", "credits", "score", "semester", "grade_level")


# 12-02 使用者：學生在確認頁按「向左轉／向右轉」選的方向（順時針度數）。
# 用 ContextVar 傳，和讀頁進度一樣不用改 analyze_document 的參數；只有包在 use_input_rotation 裡的讀取會轉。
_input_rotation = ContextVar("ocr_input_rotation", default=0)
ROTATIONS = (0, 90, 180, 270)
_CLOCKWISE = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}


# 功能 A-07、C-06、S-06、S-15、S-26、S-31、S-32、S-34、S-35、S-39、S-40、S-53｜共用程式
# 功能 S-66、S-69、T-02、T-12、T-18｜共用程式
def normalize_rotation(value):
    """任何整數角度換成 0、90、180、270（順時針）；不是 90 的倍數就當 0。"""
    try:
        value = int(value or 0) % 360
    except (TypeError, ValueError):
        return 0
    return value if value in ROTATIONS else 0


# 功能 S-15、S-31、S-34、S-35｜共用程式
@contextmanager
def use_input_rotation(degrees):
    """這段期間 load_document_pages 讀出的每一頁先順時針轉 degrees 度，再交給辨識或縮圖。"""
    token = _input_rotation.set(normalize_rotation(degrees))
    try:
        yield
    finally:
        _input_rotation.reset(token)


# 把圖片順時針轉正
# 功能 A-07、C-06、S-06、S-15、S-26、S-31、S-32、S-34、S-35、S-39、S-40、S-53｜共用程式
# 功能 S-66、S-69、T-02、T-12、T-18｜共用程式
def rotate_clockwise(image, degrees):
    degrees = normalize_rotation(degrees)
    return image.transpose(_CLOCKWISE[degrees]) if degrees else image


OVERSIZED_PAGE_LONG_SIDE = 3508  # A4 用 300 DPI 轉圖的長邊


def _fit_scale(width, height, scale):
    """12-02 使用者回報「頁面過大，要縮小」：手機掃描 App 常把頁面尺寸寫成像素數（例如 3507×2481 點），
    以前照 300 DPI 換算超過像素上限就整份拒收。改成轉成長邊 3508 像素（和 A4 用 300 DPI 一樣）。
    實測（docs/OCR測試資料 成績單做成這種 PDF）：放大到剛好碰上限讀到 61 門，長邊 3508 讀到 85 門，和原檔相同。"""
    if width * height * scale ** 2 <= MAX_PAGE_PIXELS:
        return scale
    return min((MAX_PAGE_PIXELS / (width * height)) ** 0.5, OVERSIZED_PAGE_LONG_SIDE / max(width, height))


SMALL_PHOTO_LONG_SIDE = 2000  # 長邊不到這個像素的成績單照片，找不到表格時放大再試
ENLARGED_LONG_SIDE = 3000  # 放大後的長邊，接近 A4 用 300 DPI 掃描（3508）
FAINT_LINE_CUTOFF = 230  # 放大後比這個灰階深的點都當成框線（原本門檻 175，糊掉的淡灰線抓不到）


# 功能 S-15｜共用程式
def enlarge_small_photo(image):
    """低解析度照片放大到長邊約 3000 像素（最多 3 倍），讓逐格讀字時字夠大。"""
    ratio = min(3.0, ENLARGED_LONG_SIDE / max(1, max(image.size)))
    if ratio <= 1:
        return image
    return image.resize((round(image.width * ratio), round(image.height * ratio)), Image.Resampling.LANCZOS)


def darken_faint_lines(image):
    """只給找框線用：把淡灰色的點變成黑色。讀字仍用沒加深的放大圖。"""
    return image.convert("L").point(lambda value: 0 if value < FAINT_LINE_CUTOFF else value).convert("RGB")


def _shrink_to_limit(image):
    """手機 5000 萬像素的照片也收：超過像素上限就等比例縮小（仍遠大於辨識建議的 3000 像素長邊）。"""
    if image.width * image.height <= MAX_PAGE_PIXELS:
        return image
    ratio = (MAX_PAGE_PIXELS / (image.width * image.height)) ** 0.5
    return image.resize((max(1, int(image.width * ratio)), max(1, int(image.height * ratio))), Image.Resampling.LANCZOS)


# 功能 A-07、C-06、S-06、S-15、S-26、S-31、S-34、S-35、S-39、S-40、S-53、S-66｜共用程式
# 功能 S-69、T-02、T-12、T-18｜共用程式
def load_document_pages(file_path, rotation=None):
    """Yield independent RGB pages; bound PDF allocation before rendering.

    rotation：每頁先順時針轉幾度；沒給就用 use_input_rotation 設的方向（建立時就讀好，不等到開始讀頁）。"""
    rotation = _input_rotation.get() if rotation is None else normalize_rotation(rotation)
    return _iter_document_pages(Path(file_path), rotation)


def _iter_document_pages(path, rotation):
    if path.suffix.lower() == ".pdf":
        try:
            import pypdfium2 as pdfium
        except ImportError as exc:
            raise RuntimeError("PDF 轉圖套件未安裝，請安裝 requirements.txt 後重試。") from exc
        try:
            with closing(pdfium.PdfDocument(str(path))) as document:
                if not 0 < len(document) <= MAX_PAGES:
                    raise RuntimeError(f"PDF 須為 1–{MAX_PAGES} 頁，請分批上傳。")
                for index in range(len(document)):
                    with closing(document[index]) as page:
                        width, height = page.get_size()
                        if width <= 0 or height <= 0:
                            raise RuntimeError("PDF 無法讀取，請確認檔案完整且未加密。")
                        scale = _fit_scale(width, height, PDF_DPI / 72)
                        with closing(page.render(scale=scale)) as bitmap:
                            yield rotate_clockwise(bitmap.to_pil().convert("RGB").copy(), rotation)
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError("PDF 無法讀取，請確認檔案完整且未加密。") from exc
    elif path.suffix.lower() in {".png", ".jpg", ".jpeg"}:
        try:
            with Image.open(path) as image:
                page = _shrink_to_limit(ImageOps.exif_transpose(image).convert("RGB"))
                yield rotate_clockwise(page.copy(), rotation)
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError("圖片無法讀取，請確認檔案完整。") from exc
    else:
        raise RuntimeError("OCR 支援 PDF、JPG、JPEG、PNG。")


# 11-30：讀到第幾頁回報給「辨識中」頁。用 ContextVar 傳，analyze_document 的參數不用改。
_page_listener = ContextVar("ocr_page_listener", default=None)


# 功能 S-15、S-31｜共用程式
@contextmanager
def watch_progress(listener):
    """這段期間的辨識每開始讀一頁，就呼叫 listener(第幾頁, 共幾頁)。"""
    token = _page_listener.set(listener)
    try:
        yield
    finally:
        _page_listener.reset(token)


# 功能 S-15、S-31｜共用程式
def report_page(page, total):
    listener = _page_listener.get()
    if listener:
        listener(page, total)


# 功能 S-15、S-31｜共用程式
def count_pages(file_path):
    """PDF 有幾頁；圖片算 1 頁。數不出來回傳 None（辨識本身會再丟出中文錯誤）。"""
    path = Path(file_path)
    if path.suffix.lower() != ".pdf":
        return 1
    try:
        import pypdfium2 as pdfium
        with closing(pdfium.PdfDocument(str(path))) as document:
            return len(document) or None
    except Exception:
        return None


# 功能 S-15、S-31｜共用程式
def numbered_pages(pages, total):
    for number, page in enumerate(pages, 1):
        report_page(number, total or number)
        yield number, page


def _groups(values, gap=3):
    groups = []
    for value in values:
        if not groups or value - groups[-1][-1] > gap:
            groups.append([value])
        else:
            groups[-1].append(value)
    return [int(median(group)) for group in groups]


# 功能 S-15、S-31｜共用程式
def detect_transcript_panels(image):
    """Find marker/name/credit/score/credit/score grids, not hardcoded page ratios.

    A wide subject column followed by four narrow numeric columns identifies
    this transcript template. The largest horizontal-rule gap is its body.
    Unsupported tables are left to the explicit unknown-layout fallback.
    """
    try:
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("表格辨識套件未安裝；請在啟動網站的 Python 環境安裝 requirements.txt。") from exc

    mask = np.asarray(image.convert("L")) < 175
    # Small rule thickness/skew tolerance; never erase strokes from OCR input.
    vertical = mask.copy()
    vertical[:, 1:] |= mask[:, :-1]
    vertical[:, :-1] |= mask[:, 1:]
    xs = _groups(np.flatnonzero(vertical.mean(axis=0) > .36).tolist(), gap=4)
    panels = []
    for i in range(len(xs) - 5):
        name_left, name_right = xs[i:i+2]
        name_width = name_right - name_left
        numeric_edges = xs[i+1:i+6]
        widths = [b-a for a, b in zip(numeric_edges, numeric_edges[1:])]
        if name_width < image.width * .07 or not widths:
            continue
        typical = median(widths)
        if typical <= 2 or name_width < typical * 3 or not all(.45*typical < w < 1.8*typical for w in widths):
            continue
        left = xs[i-1] if i and name_left-xs[i-1] < typical*1.5 else name_left
        right = numeric_edges[-1]
        rule_mask = mask[:, left:right]
        horizontal = rule_mask.copy()
        for shift in range(1, 4):
            horizontal[shift:] |= rule_mask[:-shift]
            horizontal[:-shift] |= rule_mask[shift:]
        ys = _groups(np.flatnonzero(horizontal.mean(axis=1) > .7).tolist(), gap=3)
        gaps = [(b-a, a, b) for a,b in zip(ys, ys[1:])]
        if not gaps:
            continue
        span, top, bottom = max(gaps)
        if span < image.height * .25:
            continue
        # 表頭（第 N 學年、起訖年月）從表格最上緣的橫線讀起；再往上是頁首的
        # 班級、學號，縮小後會讓文字偵測漏掉「第 N 學年」
        header_top = min((y for y in ys if top - image.height*.1 <= y < top), default=top - image.height*.1)
        panels.append({"bbox": [left, 0, right, image.height],
                       "body": (top+2, bottom-2),
                       "header_top": max(0, header_top),
                       "columns": [0, *([name_left-left] if left < name_left else []),
                                   *[x-left for x in numeric_edges]],
                       "layout_verified": False})
    if len(panels) >= 2:
        common_bottom = median(p["body"][1] for p in panels)
        for panel in panels:
            top, bottom = panel["body"]
            # A faint rule in one panel can otherwise include the first summary
            # line. Neighboring panels in this form share the same baseline.
            if abs(bottom-common_bottom) < image.height*.04:
                panel["body"] = (top, min(bottom, common_bottom))
        # 表格上緣也一樣：縮小後頁首大標題的密集字會被當成橫線，讓單一欄的表頭往上包進學號列
        common_header = median(p["header_top"] for p in panels)
        for panel in panels:
            if abs(panel["header_top"]-common_header) > image.height*.005:
                panel["header_top"] = common_header
    return panels


# 功能 S-15、S-31｜共用程式
def clean_name(text):
    # Remove a separate required/elective marker, not arbitrary leading letters.
    value = re.sub(r"^\s*(?:[必選密]\s*[|｜]|[必選]\s+)", "", text)
    value = re.sub(r"^[\s|｜>\"'“”「」:：]+", "", value).strip()
    value = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", value)
    return value


def split_course_mark(name):
    """課名後面黏著「必修」「選修」時拆開（12-24 回報：「管理學必修」對不到科目表）。回傳（課名, 必／選／None）。"""
    match = re.fullmatch(r"(.{2,}?)[\s（(]*(必修|選修)[)）]?", name or "")
    return (match[1], match[2][0]) if match else (name, None)


def _read_strip(image, top, bottom, engine):
    """整行讀一段橫條（成績單表頭或表尾）；只有本機的整行引擎才讀，失敗就當作沒讀到，不影響成績辨識。"""
    if engine != "rapidocr" or bottom - top < 8:
        return []
    from app.services.ocr_engines import recognize
    try:
        words = recognize(image.crop((0, int(top), image.width, int(bottom))), engine)
    except Exception:  # noqa: BLE001 這一段只是加強核對
        return []
    return [{**w, "bbox": [w["bbox"][0], w["bbox"][1] + top, w["bbox"][2], w["bbox"][3] + top]} for w in words]


def printed_cumulative_credits(words):
    """表尾「累計學分」那一列最大的數字（12-24 回報 F-279：拿來核對有沒有漏讀）；讀不到回傳 None。"""
    values = []
    for row in _rows(words):
        text = " ".join(w["text"] for w in sorted(row, key=lambda w: w["bbox"][0]))
        if re.search(r"累\s*計", text):
            text = re.sub(r"平\s*均\D{0,8}\d+(?:\.\d+)?", "", text)      # 累計平均不是學分
            values += [float(v) for v in re.findall(r"(?<![\d.])\d{1,3}\.\d(?!\d)", text)]
            values += [float(v) for v in re.findall(r"累\s*計\D{0,6}學\s*分\D{0,4}(\d{1,3})(?![\d.])", text)]
    values = [v for v in values if 0 < v <= 300]
    return max(values) if values else None


def missing_credit_warning(printed, courses):
    """成績單印的累計學分比讀到的及格學分多，就提醒可能漏讀。"""
    if not printed or not courses:
        return None
    read = sum(c["credits"] for c in courses if isinstance(c.get("credits"), (int, float))
               and isinstance(c.get("score"), (int, float)) and c["score"] >= 60)
    unscored = [c for c in courses if isinstance(c.get("credits"), (int, float)) and c["credits"] > 0
                and not isinstance(c.get("score"), (int, float))]
    if printed - read < 1:
        return None
    if unscored and printed - read - sum(c["credits"] for c in unscored) < 1:
        return (f"成績單下方印的累計學分是 {printed:g}，電腦讀到的及格課程是 {read:g} 學分；差在有 {len(unscored)} 門課沒有讀到分數"
                "（抵免的課本來就沒有），請對照原圖看要不要補分數。")
    return (f"成績單下方印的累計學分是 {printed:g}，但電腦讀到的及格課程加起來只有 {read:g} 學分，"
            f"可能漏讀了 {printed - read:g} 學分的課；請對照原圖把漏掉的課補上，或重拍清楚一點再上傳。")


def _confidence(words):
    scores = [w.get("confidence") for w in words]
    return min(scores) if scores and all(s is not None for s in scores) else None


def _number(words, maximum):
    if len(words) != 1:
        return None, None
    raw = words[0]["text"].strip().lstrip("*＊")
    if not re.fullmatch(r"\d{1,3}", raw) or not 0 <= int(raw) <= maximum:
        return None, None
    return int(raw), _confidence(words)


def _rows(words):
    """Sort by geometry first; tolerance scales with glyph height, not pixels."""
    if not words:
        return []
    tolerance = max(1, median(w["bbox"][3]-w["bbox"][1] for w in words) * .75)
    rows = []
    for word in sorted(words, key=lambda w: (w["bbox"][1]+w["bbox"][3])/2):
        cy = (word["bbox"][1]+word["bbox"][3])/2
        if rows and abs(cy-median((w["bbox"][1]+w["bbox"][3])/2 for w in rows[-1])) <= tolerance:
            rows[-1].append(word)
        else:
            rows.append([word])
    return rows


# 功能 S-15、S-31｜共用程式
def parse_panel_words(words, size, region_index, *, body=None, columns=None,
                      offset=0, page=1, rotation=0, layout_verified=False,
                      grade_level=None, grade_confidence=None, grade_note=None):
    from app.services.document_analysis_service import score_band

    width, height = size
    top, bottom = body or (height*.17, height*.7)
    edges = columns or [width*v for v in (.06, .65, .735, .82, .90, 1)]
    words = [w for w in words if top < (w["bbox"][1]+w["bbox"][3])/2 < bottom]
    courses = []
    previous_row = []
    for line, row in enumerate(_rows(words), 1):
        has_makeup_column = len(edges) == 7
        cells = [[] for _ in range(6 if has_makeup_column else 5)]
        for word in row:
            x = sum(word["bbox"][::2])/2
            for index, (left, right) in enumerate(zip(edges, edges[1:])):
                if left <= x < right:
                    cells[index].append(word)
                    break
        name_index = 1 if has_makeup_column else 0
        numeric_start = name_index + 1
        name_words = sorted(cells[name_index], key=lambda w: w["bbox"][0])
        raw_name = " ".join(w["text"] for w in name_words)
        _without_marker, makeup_season = split_makeup_marker(raw_name)
        course_mark = None
        if has_makeup_column:
            marker_text = "".join(w["text"] for w in cells[0])
            # 最左邊「選課別」欄：必（必修）、選（選修）；讀不到或讀成別的字就留空，不猜
            course_mark = ("必" if "必" in marker_text else "選" if "選" in marker_text else None)
            if "暑" in marker_text:
                makeup_season = "summer"
            elif "寒" in marker_text:
                makeup_season = "winter"
        name, _season = split_makeup_marker(clean_name(raw_name))
        if not name and not any(cells[numeric_start:]):
            continue
        if (has_makeup_column and name and previous_row and not cells[0]
                and not any(cells[numeric_start:])):
            # 12-02：課名太長跨兩行（例：「進階分類通識課程-國文藝術」「類(文學與人生)」），
            # 第二行沒有選課別、學分、成績；接回上一列的課名，不另外變成一筆沒有學期的課。
            for course in previous_row:
                course["course_name"] += name
                course["source_bbox"][3] = min(height, max(w["bbox"][3] for w in row) + 3)
                course["review_reasons"].append("課名跨兩行，已接成一個名稱，請核對。")
                course["needs_confirmation"] = True
            previous_row = []
            continue
        row_start = len(courses)
        # The body is geometrically bounded; never treat a 0-credit row as noise.
        semesters = [s for s in range(2) if cells[numeric_start+s*2] or cells[numeric_start+1+s*2]] or [None]
        for semester in semesters:
            credit_words = cells[numeric_start+semester*2] if semester is not None else []
            score_words = cells[numeric_start+1+semester*2] if semester is not None else []
            credits, credit_conf = _number(credit_words, 10)
            score, score_conf = _number(score_words, 100)
            confidence = {"course_name": _confidence(name_words) if name else None,
                          "credits": credit_conf, "score": score_conf,
                          "semester": None, "grade_level": grade_confidence}
            reasons = [] if layout_verified else ["學期依表格位置推定，請核對表頭。"]
            if grade_level is None:
                reasons.append("年級表頭未辨識完整，請核對。")
            elif grade_note:
                reasons.append(grade_note)
            for field, label, value in (("course_name", "科目", name), ("credits", "學分", credits), ("score", "成績", score)):
                if value is None or value == "":
                    reasons.append(f"{label}未讀取完整。")
                elif confidence[field] is None or confidence[field] < .85:
                    reasons.append(f"{label}辨識信心不足，請對照原圖。")
            courses.append({"course_name": name or "課名待確認", "credits": credits,
                "score": score, "score_band": score_band(score),
                "makeup_season": makeup_season, "course_mark": course_mark,
                "semester": ("第一學期", "第二學期")[semester] if semester is not None else None,
                "grade_level": grade_level,
                "source_page": page, "source_line": line, "source_region": region_index,
                "source_rotation": rotation,
                "source_bbox": [offset, max(0, min(w["bbox"][1] for w in row)-3),
                                offset+width, min(height, max(w["bbox"][3] for w in row)+3)],
                "field_confidence": confidence, "needs_confirmation": bool(reasons),
                "review_reasons": reasons,
                "raw_cells": [[w["text"] for w in cell] for cell in cells]})
        previous_row = courses[row_start:]
    return [apply_name_correction(course) for course in courses]


# 功能 S-15、S-31｜共用程式
def grade_from_header(words):
    text = unicodedata.normalize("NFKC", "".join(w["text"] for w in words))
    text = re.sub(r"\s+", "", text)
    # RapidOCR 常把「學」讀成簡體「学」或形近字「举」；只在「第N_年」這個固定格式裡放寬
    match = re.search(r"(?:第([1-5一二三四五])[學学举]年|(?<!\d)([1-5一二三四五])年[級级])", text)
    if not match:
        return None, None
    value = next(v for v in match.groups() if v)
    value = str("一二三四五".index(value)+1) if value in "一二三四五" else value
    return f"{value}年級", _confidence(words)


# 功能 S-15、S-31｜共用程式
def school_year_from_header(words):
    """表頭的起訖年月（例：113年8月至114年6月）→ 起始年 113；讀不到或不是相連兩年回傳 None。"""
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", "".join(w["text"] for w in words)))
    match = re.search(r"(?<!\d)(\d{2,3})年\d{1,2}月至(\d{2,3})年", text)
    if not match or int(match.group(2)) != int(match.group(1)) + 1:
        return None
    return int(match.group(1))


# 功能 S-15、S-31｜共用程式
def resolve_panel_grades(headers):
    """依序（由左到右）的各學年表頭文字 → [(年級, 信心, 推定說明)]。

    「第 N 學年」緊貼表格上緣橫線，縮小的圖片常被文字偵測整行漏掉，起訖年月那行卻讀得到。
    漏讀的學年用同頁已讀到的學年推算：先比起訖年的差距，沒有年份才比欄位順序；推算的一律標示請核對。
    """
    resolved = [(*grade_from_header(words), None) for words in headers]
    years = [school_year_from_header(words) for words in headers]
    known = [(i, int(grade[0])) for i, (grade, _conf, _note) in enumerate(resolved) if grade]
    if not known and len(headers) == 5:
        # 12-02 公開站實測：低解析度照片放大後五個學年的「第 N 學年」一個都讀不出來（讀成「第车」），
        # 但五專成績單固定由左到右排第 1～5 學年；剛好找到 5 欄就照順序推定，一律標示請核對。
        return [(f"{i}年級", None, "年級表頭未辨識，依五個學年欄由左到右推定，請核對。") for i in range(1, 6)]
    for i, (grade, _conf, _note) in enumerate(resolved):
        if grade or not known:
            continue
        by_year = [number + years[i] - years[k] for k, number in known if years[i] and years[k]]
        if by_year:
            guesses, note = by_year, "年級表頭未辨識，依起訖年月推定，請核對。"
        else:
            guesses, note = [number + i - k for k, number in known], "年級表頭未辨識，依學年欄位順序推定，請核對。"
        if len(set(guesses)) == 1 and 1 <= guesses[0] <= 5:
            resolved[i] = (f"{guesses[0]}年級", None, note)
    return resolved


# 功能 S-15、S-31｜共用程式
def parse_unknown_rows(words, *, page, size, rotation=0):
    """Retain incomplete candidate rows without guessing multi-semester columns."""
    from app.services.document_analysis_service import score_band
    courses = []
    cell = r"(?:[＊*]?\d\S*|\?+|—|待確認)"
    for line, row in enumerate(_rows(words), 1):
        raw = " ".join(w["text"] for w in sorted(row, key=lambda w:w["bbox"][0]))
        # Start at the first numeric/unknown cell, not the last valid suffix:
        # damaged scores such as 7S must never become part of the subject name.
        match = re.fullmatch(rf"(.+?)\s+({cell}(?:\s+\S+)*)", raw.strip())
        if not match:
            continue
        _without_marker, makeup_season = split_makeup_marker(match[1])
        name, _season = split_makeup_marker(clean_name(match[1]))
        name, course_mark = split_course_mark(name)
        values = match[2].split()
        if re.search(r"學號|姓名|總計|總修|累計|平均|列印|學年度|學分|科目|課程名稱", name):
            continue
        credits = score = None
        def number(text, limit):
            text = text.lstrip("*")
            return int(text) if text.isdigit() and int(text) <= limit else None
        if len(values) == 2:
            credits, score = number(values[0], 10), number(values[1], 100)
        # A lone 0..10 could be a score OR credits. Keep its raw cell without
        # assigning a meaning until a human verifies the original columns.
        courses.append({"course_name": name or "課名待確認", "credits": credits,
            "score": score, "score_band": score_band(score), "semester": None,
            "grade_level": None, "makeup_season": makeup_season, "course_mark": course_mark,
            "field_confidence": {field: None for field in FIELDS},
            "needs_confirmation": True, "review_reasons": [
                "未辨識到支援的表格版型，請對照原圖核對所有欄位。",
                "同列有多組數字，未自動配對學期；請核對並補齊課程。" if len(values)>2
                else "欄位依同行文字暫存，缺漏資料需人工補齊。"],
            "source_page": page, "source_line": line, "source_rotation": rotation,
            "source_bbox": [max(0,min(w["bbox"][0] for w in row)-3),
                            max(0,min(w["bbox"][1] for w in row)-3),
                            min(size[0],max(w["bbox"][2] for w in row)+3),
                            min(size[1],max(w["bbox"][3] for w in row)+3)],
            "raw_cells": values})
    return [apply_name_correction(course) for course in courses]


def _text_orientation_score(words):
    """方向對的時候讀得出很多有把握（0.8 以上）的字串；方向錯時多半是低把握的碎字。
    12-02 實測橫躺的成績單照片：轉對方向 86 個、原方向 41 個（1000 像素）；只比中文字數差距不夠明顯。"""
    return sum(1 for word in words if (word.get("confidence") or 0) >= .8 and str(word.get("text", "")).strip())


# 功能 S-15｜共用程式
def best_text_rotation(image, engine):
    """成績單找不到表格框線時，四個方向各讀一次字，回傳讀出最多可信中文字的角度（逆時針 0／90／180／270）。
    為了快，先把圖縮放到最長邊約 1000 像素再讀；0 度沒有明顯比較差就維持原方向，不亂轉。"""
    from app.services.ocr_engines import recognize
    scale = 1000 / max(1, max(image.size))
    base = image.convert("RGB").resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))),
                                       Image.Resampling.LANCZOS)
    scores = {}
    for angle in (0, 270, 90, 180):
        candidate = base.rotate(angle, expand=True) if angle else base
        try:
            scores[angle] = _text_orientation_score(recognize(ImageOps.expand(candidate, border=12, fill="white"), engine))
        except Exception:
            scores[angle] = 0.0
    best = max(scores, key=scores.get)
    # 原方向至少要被明顯贏過（多 50% 且多 15 個）才轉，免得正的文件被轉歪
    if best and scores[best] > max(scores[0] * 1.5, scores[0] + 15):
        return best
    return 0


def _recognize_crop(image, box, engine, *, scale=None):
    from app.services.ocr_engines import recognize
    try:
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("表格辨識套件未安裝，請使用已安裝 requirements.txt 的 Python 環境。") from exc

    crop = image.crop(tuple(int(v) for v in box)).convert("RGB")
    # Grid borders can survive a slightly tilted crop. Remove only continuous
    # vertical runs longer than a glyph, never columns selected by ink density.
    dark = np.asarray(crop.convert("L")) < 200
    run = np.zeros(crop.width, dtype=int)
    longest = run.copy()
    for scanline in dark:
        run = (run + 1) * scanline
        longest = np.maximum(longest, run)
    borders = longest > max(40, crop.height*.2)
    if borders.any():
        pixels = np.asarray(crop).copy()
        pixels[:, borders] = 255
        crop = Image.fromarray(pixels)
        dark[:, borders] = False
    if int(dark.sum()) < 10:
        return []
    if scale is None:
        scale = min(3, max(2, 1000 / max(1, crop.height)))
    elif not 1 <= scale <= 3:
        raise ValueError("OCR 影像倍率須介於 1 到 3。")
    enlarged = crop.resize((round(crop.width*scale), round(crop.height*scale)), Image.Resampling.LANCZOS)
    # White border keeps edge glyphs away from the recognition boundary.
    padded = ImageOps.expand(enlarged, border=12, fill="white")
    words = recognize(padded, engine)
    for word in words:
        x1,y1,x2,y2 = word["bbox"]
        word["bbox"] = [(x1-12)/scale+box[0], (y1-12)/scale+box[1],
                        (x2-12)/scale+box[0], (y2-12)/scale+box[1]]
    return words


def _ink_without_rules(ink):
    """移除直線框線：一整條 x 在表格本體超過一半高度都有墨水的就是框線（含掃描偏移、較粗的線）。"""
    import numpy as np

    rules = ink.mean(axis=0) > .5
    rules[1:] |= rules[:-1]
    rules[:-1] |= rules[1:]
    cleaned = ink.copy()
    cleaned[:, rules] = False
    # 12-02：手機拍的成績單直線略為傾斜，每個 x 只有部分高度是線（不到一半），上面的規則抓不到，
    # 殘留的線把整欄每一列連成一塊（第四學年 11 門課一門都讀不到）。
    # 再逐點移除「上下連續很長」的墨水：字最高約幾十像素，框線即使傾斜，每個 x 仍連續上百像素。
    min_run = max(60, round(ink.shape[0] * .05))
    down = np.zeros(ink.shape, dtype=np.int32)
    up = np.zeros(ink.shape, dtype=np.int32)
    run = np.zeros(ink.shape[1], dtype=np.int32)
    for y in range(ink.shape[0]):
        run = (run + 1) * cleaned[y]
        down[y] = run
    run[:] = 0
    for y in range(ink.shape[0] - 1, -1, -1):
        run = (run + 1) * cleaned[y]
        up[y] = run
    cleaned[down + up - 1 >= min_run] = False
    return cleaned


def _text_row_bands(ink, columns):
    """用墨水投影找出表格內每一列文字的上下範圍；不靠文字框偵測。

    先移除直線框線，再只看各欄內部；整列幾乎塗滿的是橫線框線，不算文字。
    同一個字內的空隙（例如「二」「三」）比列與列的間距小，依文字高度合併。
    """
    import numpy as np

    spans = _cell_spans(ink, columns)
    ink = _ink_without_rules(ink)
    interior = np.zeros(ink.shape[0], dtype=int)
    for (c_left, c_right), (x1, x2) in zip(zip(columns, columns[1:]), spans):
        if c_right - c_left > 10 and x2 > x1:
            interior += ink[:, x1:x2].sum(axis=1)
    interior[ink.mean(axis=1) > .6] = 0
    runs, start = [], None
    for y, value in enumerate(interior >= 2):
        if value and start is None:
            start = y
        elif not value and start is not None:
            runs.append([start, y])
            start = None
    if start is not None:
        runs.append([start, len(interior)])
    if not runs:
        return []
    typical = float(np.percentile([b - a for a, b in runs], 75))
    merged = [runs[0]]
    for a, b in runs[1:]:
        if a - merged[-1][1] < max(2, typical * .3):
            merged[-1][1] = b
        else:
            merged.append([a, b])
    shortest = max(4, typical * .35)
    bands = [(a, b) for a, b in merged if b - a >= shortest]
    return [(a, b) for a, b in _split_tall_bands(bands, interior) if b - a >= shortest]


def _split_tall_bands(bands, interior):
    """12-02：拍照的成績單列距不均，兩列只隔幾個像素（空隙還有雜點）就被併成一列。
    比一般列高很多的，在中段墨水最少的地方切開；切點離上下緣至少半列高，同一列字裡的空隙不會被切。"""
    if len(bands) < 3:
        return bands
    row = median(b - a for a, b in bands)
    result = []
    pending = list(bands)
    while pending:
        a, b = pending.pop(0)
        if b - a <= row * 1.6:
            result.append((a, b))
            continue
        lo, hi = a + int(row * .5), b - int(row * .5)
        if hi <= lo:
            result.append((a, b))
            continue
        cut = lo + int(interior[lo:hi].argmin())
        if interior[cut] > interior[a:b].max() * .1:
            result.append((a, b))  # 中段沒有明顯的空隙：可能是兩行的課名，不硬切
            continue
        upper_end, lower_start = cut, cut
        while upper_end > a and interior[upper_end - 1] <= interior[cut]:
            upper_end -= 1
        while lower_start < b and interior[lower_start] <= interior[cut]:
            lower_start += 1
        pending[:0] = [(a, upper_end), (lower_start, b)]
    return result


def _cell_spans(raw_ink, columns):
    """每一欄真正放字的範圍（欄內 x 起訖），避開框線。

    原本固定內縮 4 像素。12-02 手機拍的成績單直線又粗又斜、斷斷續續，殘影落在欄線內側 5～8 像素，
    被裁進數字格讀成「|3」「I」（學分讀不到、多出假的第二學期）。
    改成從欄線往內看：整欄有一定比例高度都有墨水的 x 是框線殘影（字排在欄中間，不會每列都落在同一個 x），
    一路跳過才開始算格子；最多跳 12 像素，再少也維持原本的 4 像素。"""
    occupancy = raw_ink.mean(axis=0)
    width = len(occupancy)

    def rule_end(x, step):
        last = x
        for offset in range(1, 13):
            probe = x + step * offset
            if not 0 <= probe < width or occupancy[probe] <= .04:
                break
            last = probe
        return last

    spans = []
    for c_left, c_right in zip(columns, columns[1:]):
        x1 = max(c_left + 4, rule_end(c_left, 1) + 2)
        x2 = min(c_right - 4, rule_end(min(c_right, width - 1), -1) - 2)
        spans.append((x1, x2))
    return spans


def _recognize_panel_cells(image, panel):
    """RapidOCR 專用：逐列、逐格只做文字辨識，回傳與 recognize() 相同格式的文字框（原圖座標）。

    窄小的學分／成績欄用文字框偵測時，兩位數會被拆成兩個框或漏掉一位數（例如 70 只剩 0），
    伺服器版模型在又高又窄的欄位裁切上甚至偵測不到任何文字；整格直接辨識可避免這兩個問題。
    """
    import numpy as np
    from app.services.ocr_engines import recognize_rapidocr_line

    left, _, right, _ = panel["bbox"]
    top, bottom = (int(v) for v in panel["body"])
    columns = panel["columns"]
    gray = np.asarray(image.convert("L"))
    raw_ink = gray[top:bottom, int(left):int(right)] < 175
    ink = _ink_without_rules(raw_ink)
    words = []
    spans = _cell_spans(raw_ink, columns)
    for y1, y2 in _text_row_bands(raw_ink, columns):
        height = y2 - y1
        for (c_left, c_right), (x1, x2) in zip(zip(columns, columns[1:]), spans):
            if x2 - x1 < 4:
                continue
            cell = ink[y1:y2, x1:x2]
            if int(cell.sum()) < 8:
                continue  # 空格：不辨識，避免把空白讀成「−」之類的符號
            ink_rows = np.flatnonzero(cell.any(axis=1))
            if ink_rows[-1] - ink_rows[0] + 1 < max(6, height * .4):
                # 框線殘影、污點只有幾個像素高；真正的字（連「1」）會上下跨過一定高度。
                # 實例：表頭底線殘影落在空白成績格，被讀成「1」而多出一筆不及格的假課程。
                continue
            xs = np.flatnonzero(cell.any(axis=0))
            pad = max(4, round(height * .25))
            crop_box = (int(left) + x1 + max(0, xs[0] - pad), top + max(0, y1 - pad),
                        int(left) + x1 + min(x2 - x1, xs[-1] + 1 + pad), top + min(ink.shape[0], y2 + pad))
            crop = image.crop(crop_box).convert("RGB")
            scale = max(1.0, 40 / max(1, crop.height))
            if scale > 1:
                crop = crop.resize((round(crop.width * scale), round(crop.height * scale)), Image.Resampling.LANCZOS)
            recognized = recognize_rapidocr_line(ImageOps.expand(crop, border=8, fill="white"))
            if recognized is None:
                continue
            text, confidence = recognized
            if not any(char.isalnum() for char in text):
                continue  # 掃描污點常被讀成「.」「−」，只有標點的不算文字
            words.append({"text": text, "confidence": confidence,
                          "bbox": [float(left + c_left + 3), float(top + y1), float(left + c_right - 3), float(top + y2)]})
    return words


# 依文件類型辨識並整理由畫面核對的欄位。
# 讀寫的資料表：系統設定
# 功能 S-15、S-31｜共用程式
def analyze(document_type, file_path, engine):
    from app.services.document_analysis_service import parse_ocr_text
    from app.services.credential_analysis import (
        TECHNICIAN_REGIONS, analyze_technician_regions, recognize_credential_region,
        recognize_level_fallback, recognize_number_fallback,
    )

    courses, credentials, traces, texts, evidence = [], [], [], [], []
    warnings, unparsed_pages = [], []
    identity_words, printed_credits = [], []  # 表頭的姓名學號（只在本機比對，不存進資料庫）、表尾的累計學分
    credential_analysis = None
    credential_analyses = []
    total_pages = count_pages(file_path) if _page_listener.get() else None
    pages = load_document_pages(file_path)
    try:
        for page_number, original in numbered_pages(pages, total_pages):
            before_count = len(courses)+len(credentials)
            page_credential_analysis = None
            image, rotation, panels = original, 0, []
            if document_type == "transcript":
                # Orientation is selected by table geometry, not course count.
                candidates = []
                for angle in (0, 270, 90, 180):
                    candidate = original.rotate(angle, expand=True) if angle else original
                    detected = detect_transcript_panels(candidate)
                    if detected:
                        candidates.append((len(detected), angle, candidate, detected))
                if not candidates and max(original.size) < SMALL_PHOTO_LONG_SIDE:
                    # 12-02 公開站實測：1024 像素的成績單照片框線被糊成淡灰色，比找框線的門檻淺，四個方向都找不到表格，
                    # 只好整頁讀、成績幾乎讀不到。放大到 A4 掃描的大小再把淡線加深來找表格，找到就用放大圖逐格讀字。
                    enlarged = enlarge_small_photo(original)
                    for angle in (0, 270, 90, 180):
                        candidate = enlarged.rotate(angle, expand=True) if angle else enlarged
                        detected = detect_transcript_panels(darken_faint_lines(candidate))
                        if detected:
                            candidates.append((len(detected), angle, candidate, detected))
                    if candidates:
                        warnings.append(f"第 {page_number} 頁照片解析度低，系統已放大再讀；小字容易讀錯，請對照原圖逐筆核對。")
                if candidates:
                    _, rotation, image, panels = max(candidates, key=lambda item: item[0])
                elif not _input_rotation.get():
                    # 12-02 公開站實測：低解析度、橫躺的成績單照片在四個方向都找不到表格框線，就停在原方向讀出亂碼。
                    # 找不到表格時改用「實際讀字」判斷方向：哪個方向讀出最多有把握的中文字就用哪個（學生自己轉過就不再猜）。
                    rotation = best_text_rotation(original, engine)
                    if rotation:
                        image = original.rotate(rotation, expand=True)
                        warnings.append(f"第 {page_number} 頁看起來是橫的或倒的，系統已自動轉正再讀；請對照原圖確認方向。")
            # Technician credentials are read from focused regions below. A
            # full-page Paddle pass before those crops duplicated the most
            # expensive inference and was especially costly on reflective,
            # patterned cards. Keep full-page OCR for transcripts; use it as a
            # credential fallback only when the focused pass cannot classify.
            page_words = []
            if panels:
                read_panels = []
                for region, panel in enumerate(panels, 1):
                    left, _, right, _ = panel["bbox"]
                    top, bottom = panel["body"]
                    words = []
                    from app.services.ocr_engines import LINE_LEVEL_ENGINES
                    paddle = engine in LINE_LEVEL_ENGINES
                    if engine == "rapidocr":
                        # 逐格只做文字辨識；見 _recognize_panel_cells 說明
                        words = _recognize_panel_cells(image, panel)
                    else:
                        for index, (c_left, c_right) in enumerate(zip(panel["columns"], panel["columns"][1:])):
                            box = [left+c_left+2, top, left+c_right-2, bottom]
                            # Keep high-resolution subject names; raw-size numeric
                            # cells were at least as complete on the reference form.
                            words.extend(_recognize_crop(image, box, engine,
                                          scale=1 if paddle and index else None))
                    if not words:
                        # Empty future-year panels still have printed headers.
                        # There is no course to assign that year to. Keep a
                        # placeholder so panel order still counts this column.
                        read_panels.append((region, panel, [], []))
                        continue
                    header_words = _recognize_crop(image, [left, panel["header_top"], right, top], engine,
                                                   scale=1 if paddle else None)
                    page_words.extend(header_words)
                    page_words.extend(words)
                    read_panels.append((region, panel, words, header_words))
                # 12-24 回報 F-279：表格外面的字原本不讀，別人的成績單看不出來、漏讀也看不出來
                identity_words.append(_read_strip(image, 0, min(p["body"][0] for p in panels), engine))
                printed_credits.append(printed_cumulative_credits(
                    _read_strip(image, min(p["body"][1] for p in panels), image.height, engine)))
                grades = resolve_panel_grades([header_words for *_rest, header_words in read_panels])
                for (region, panel, words, _header), (grade, grade_conf, grade_note) in zip(read_panels, grades):
                    left, _, right, _ = panel["bbox"]
                    local_words = [{**w, "bbox": [w["bbox"][0]-left, w["bbox"][1], w["bbox"][2]-left, w["bbox"][3]]} for w in words]
                    courses.extend(parse_panel_words(local_words, (right-left, image.height), region,
                        body=panel["body"], columns=panel["columns"], offset=left,
                        page=page_number, rotation=rotation, grade_level=grade, grade_confidence=grade_conf,
                        grade_note=grade_note))
            else:
                if document_type != "credential":
                    page_words = _recognize_crop(image, [0,0,image.width,image.height], engine)
                    identity_words.append(page_words)
                text_rows = _rows(page_words)
                raw = "\n".join(" ".join(w["text"] for w in sorted(row, key=lambda w:w["bbox"][0])) for row in text_rows)
                if document_type == "transcript":
                    parsed = {"courses": parse_unknown_rows(page_words, page=page_number,
                              size=image.size, rotation=rotation), "credentials": []}
                    warnings.append(f"第 {page_number} 頁版型尚未確認，可能有未配對文字；請完整核對原始頁面。")
                else:
                    if engine == "rapidocr":
                        # 整張辨識（不放大）後依標籤找欄位：學生上傳的證照邊界、比例不一，固定比例切區會錯開
                        from app.services.credential_analysis import technician_regions_from_page_words
                        from app.services.ocr_engines import recognize

                        page_words = recognize(image, engine)
                        raw = "\n".join(" ".join(w["text"] for w in sorted(row, key=lambda w: w["bbox"][0]))
                                        for row in _rows(page_words))
                        regions = technician_regions_from_page_words(page_words)
                        candidate = analyze_technician_regions(regions, page=page_number)
                    else:
                        title_ratio = TECHNICIAN_REGIONS["title"]
                        title_box = [title_ratio[0] * image.width, title_ratio[1] * image.height,
                                     title_ratio[2] * image.width, title_ratio[3] * image.height]
                        title_words = recognize_credential_region(image, title_box, engine)
                        title_words.extend(word for word in page_words if "技術士證" in word["text"])
                        regions = {"title": title_words}
                        candidate = analyze_technician_regions(regions, page=page_number)
                        if candidate is None:
                            for key in ("certificate_number", "occupation", "issue_date"):
                                ratio = TECHNICIAN_REGIONS[key]
                                box = [ratio[0] * image.width, ratio[1] * image.height,
                                       ratio[2] * image.width, ratio[3] * image.height]
                                regions[key] = recognize_credential_region(image, box, engine)
                            candidate = analyze_technician_regions(regions, page=page_number)
                    if candidate:
                        for key, ratio in TECHNICIAN_REGIONS.items():
                            if key in regions:
                                continue
                            box = [ratio[0] * image.width, ratio[1] * image.height,
                                   ratio[2] * image.width, ratio[3] * image.height]
                            regions[key] = recognize_credential_region(image, box, engine)
                        page_credential_analysis = analyze_technician_regions(regions, page=page_number)
                        if page_credential_analysis["fields"]["certificate_number"]["value"] is None:
                            number_words = recognize_number_fallback(image)
                            if number_words:
                                regions["certificate_number"] = number_words
                                page_credential_analysis = analyze_technician_regions(
                                    regions, page=page_number)
                        if page_credential_analysis["fields"]["level"]["value"] is None:
                            level_words = recognize_level_fallback(image, engine)
                            if level_words:
                                regions["level"] = level_words
                                page_credential_analysis = analyze_technician_regions(
                                    regions, page=page_number)
                        credential_analyses.append(page_credential_analysis)
                        if credential_analysis is None:
                            credential_analysis = page_credential_analysis
                        fields = page_credential_analysis["fields"]
                        if fields["occupation"]["value"]:
                            parsed = {"courses": [], "credentials": [{
                                "credential_name": fields["occupation"]["value"],
                                "level": fields["level"]["value"],
                                "issuing_organization": fields["issuer"]["value"],
                                "issue_date": fields["issue_date"]["value"],
                                "source_page": page_number,
                            }]}
                        else:
                            parsed = {"courses": [], "credentials": []}
                        if engine != "rapidocr":  # RapidOCR 的整頁文字已包含各欄位
                            page_words.extend(word for words in regions.values() for word in words)
                    else:
                        if not page_words:
                            page_words = _recognize_crop(
                                image, [0, 0, image.width, image.height], engine)
                            text_rows = _rows(page_words)
                            raw = "\n".join(
                                " ".join(w["text"] for w in sorted(row, key=lambda w: w["bbox"][0]))
                                for row in text_rows)
                        try:
                            parsed = parse_ocr_text(document_type, raw)
                        except RuntimeError:
                            parsed = {"courses": [], "credentials": []}
                for item in parsed["credentials"]:
                    item["source_page"] = page_number
                courses.extend(parsed["courses"])
                credentials.extend(parsed["credentials"])
            if len(courses)+len(credentials) == before_count and page_credential_analysis is None:
                unparsed_pages.append(page_number)
                warnings.append(f"第 {page_number} 頁未擷取到課程或證照，請核對原始頁面並補登。")
            texts.append("\n".join(w["text"] for w in page_words))
            evidence.append({"page": page_number, "rotation": rotation, "words": page_words})
            # 保存這一頁的圖片處理方式（確認頁「查看 OCR 辨識過程」用 ocr_trace 翻成中文）
            page_trace = {"step": "page_ocr", "page": page_number, "engine": engine,
                          "document_type": document_type,
                          "source": "pdf" if str(file_path).lower().endswith(".pdf") else "image",
                          "original_width": original.width, "original_height": original.height,
                          "rotation": rotation, "panel_count": len(panels),
                          "width": image.width, "height": image.height}
            if page_trace["source"] == "pdf":
                page_trace["dpi"] = PDF_DPI
            if document_type == "transcript":
                page_trace["tried_rotations"] = [0, 270, 90, 180]
            if engine == "rapidocr":
                from app.services.ocr_engines import configured_rapidocr_settings
                tier, device, _ = configured_rapidocr_settings()
                page_trace.update({"model_tier": tier, "device": device})
            traces.append(page_trace)
            if page_credential_analysis:
                traces.append({"step": "credential_fields_parsed", "page": page_number,
                               "document_kind": page_credential_analysis["document_kind"],
                               "needs_review": page_credential_analysis["needs_review"]})
    finally:
        if hasattr(pages, "close"):
            pages.close()
    if document_type == "credential" and not credentials and credential_analysis is None:
        credential_analysis = {
            "source_page": unparsed_pages[0] if unparsed_pages else None,
            "document_kind": "unrecognized_credential",
            "document_label": "證照類型未辨識",
            "needs_review": True,
            "fields": {},
            "steps": ["整頁 OCR 與證照標題區域重讀", "未取得足夠文字；請對照原圖手動填寫"],
        }
        traces.append({"step": "credential_manual_review", "needs_review": True})
        warnings.append("證照類型與欄位未能可靠辨識，請對照原圖人工填寫。")
        credential_analyses.append(credential_analysis)
    if not courses and not credentials and credential_analysis is None:
        raise RuntimeError("未辨識到可確認的資料；請提供清晰、正向的原始檔案。")
    if document_type == "transcript":
        missing = missing_credit_warning(max((v for v in printed_credits if v), default=None), courses)
        if missing:
            warnings.insert(0, missing)
    return {"document_type": document_type, "courses": courses, "credentials": credentials,
            "identity_words": identity_words, "credential_analysis": credential_analysis, "credential_analyses": credential_analyses,
            "academic_summary": [], "raw_text": "\n\n".join(texts), "ocr_evidence": evidence,
            "unparsed_pages": unparsed_pages,
            "warnings": ["電腦讀字時的「把握程度」不等於讀對的比例；請對照原圖逐筆核對。", *warnings],
            "source": {"file_name": Path(file_path).name, "engine": engine,
                       "document_type": document_type, "page_count": len(evidence)},
            "source_file_available": True, "processing_steps": traces}
