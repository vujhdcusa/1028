"""學校系統截圖（缺曠、獎懲）在本機讀字（2026-12-17 使用者決定；評審問「缺曠和獎懲也能用圖片上傳吧」）。

- 全程用本機文字辨識，不送外部 AI。
- 長截圖自動切段：辨識引擎會把最長邊縮到 2000 像素，整張丟進去字會變太小。
  12-17 用假獎懲表實測：高 6160 像素整張讀 0/180 列、切段讀 180/180 列。
- 這裡只負責「把圖變成有位置的字」和缺曠合計表；獎懲表的整理在 award_record_service.parse_screenshot()。
"""
from contextlib import closing
from functools import lru_cache
from io import BytesIO
import re

from PIL import Image, ImageOps, UnidentifiedImageError

from app.services.pdf_lock import one_at_a_time
from app.services import attendance_import as attendance
from app.services import input_guard, ocr_engines

EXTENSIONS = {"png", "jpg", "jpeg", "pdf"}
MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 40_000_000
MAX_LONG_SIDE = 20_000
MAX_PDF_PAGES = 10
MAX_SCAN_PAGES = 4     # 掃描檔要一頁一頁看圖，太多頁會等很久
AWARD_FILE_MESSAGE = "這份看起來是獎懲記錄，不是缺曠記錄。請到左邊選單「匯入獎懲」上傳。"
SLICE_HEIGHT = 1500   # 一段的高度；要比引擎的 2000 像素上限小，字才不會被縮小
WHOLE_LIMIT = 1900     # 這個高度以內不會被縮小，整張讀就好
SLICE_OVERLAP = 160   # 上下兩段重疊的高度，避免一列字剛好被切成兩半
ID_WORDS = ("全民健康保險", "健保卡", "國民身分證", "役別", "配偶", "出生地")
_VARIANTS = str.maketrans({"遅": "遲", "丧": "喪", "奨": "獎", "吿": "告"})


class ScreenshotError(ValueError):
    """讀不出來；訊息直接給學生看（中文）。"""


@lru_cache(maxsize=1)
def _converter():
    from opencc import OpenCC
    return OpenCC("s2tw")   # 只換字形；證照用的 s2twp 會連用詞一起換（「項目」變「專案」），這裡要照原文


def clean(text):
    """去空白、簡體與異體字轉成正體，用詞照原文不改。"""
    return re.sub(r"\s+", "", _converter().convert(str(text or "").translate(_VARIANTS)))


def load_images(filename, content):
    """檢查檔案後轉成圖片清單（PDF 一頁一張）。照上傳防呆規定第 1～5 條。"""
    extension = str(filename or "").rsplit(".", 1)[-1].lower()
    if extension not in EXTENSIONS:
        raise ScreenshotError("只接受 PNG、JPG 或 PDF，請換一個檔案。")
    if len(content) > MAX_BYTES:
        raise ScreenshotError("檔案太大，請縮小到 10 MB 以內。")
    try:
        input_guard.check_file_content(filename, content)
    except ValueError as error:
        raise ScreenshotError(str(error)) from None
    if extension == "pdf":
        return _pdf_images(content)
    try:
        with Image.open(BytesIO(content)) as source:
            if source.width * source.height > MAX_PIXELS or max(source.size) > MAX_LONG_SIDE:
                raise ScreenshotError("這張圖太長或太大，請分成兩三張截圖，一次上傳一張。重疊的部分不會重複計算。")
            return [ImageOps.exif_transpose(source).convert("RGB")]
    except ScreenshotError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ScreenshotError("看不懂這張圖片，請重新截圖後再上傳。") from None


@one_at_a_time
def _pdf_images(content):
    import pypdfium2 as pdfium
    try:
        with closing(pdfium.PdfDocument(content)) as document:
            if not 1 <= len(document) <= MAX_PDF_PAGES:
                raise ScreenshotError(f"PDF 請在 1 至 {MAX_PDF_PAGES} 頁以內。")
            images = []
            for page in document:
                with closing(page):
                    scale = min(2, 3508 / max(page.get_size()))
                    images.append(page.render(scale=scale).to_pil().convert("RGB"))
            return images
    except pdfium.PdfiumError:
        raise ScreenshotError("PDF 無法讀取，請確認檔案完整且未加密。") from None


@one_at_a_time
def pdf_page_words(content):
    """PDF 裡本來就有文字時（學校網頁「另存 PDF」），直接取字和位置，不用看圖猜字（12-28）。
    回傳每頁一份 [{text, bbox}]，座標和 load_images() 的圖相同；那一頁沒有文字（掃描檔）就是 None。"""
    import pypdfium2 as pdfium
    pages = []
    with closing(pdfium.PdfDocument(content)) as document:
        for page in document:
            with closing(page), closing(page.get_textpage()) as text_page:
                width, height = page.get_size()
                scale = min(2, 3508 / max(width, height))
                chars = []
                for index in range(min(text_page.count_chars(), 25000)):
                    char = attendance.plain_char(chr(pdfium.raw.FPDFText_GetUnicode(text_page.raw, index)))
                    left, bottom, right, top = text_page.get_charbox(index, loose=True)
                    if char.isspace() or not char.isprintable() or right <= left or top <= bottom:
                        continue
                    chars.append((left * scale, (height - top) * scale, right * scale, (height - bottom) * scale, char))
                pages.append(_join_chars(chars) if len(chars) >= 20 else None)
    return pages


def _join_chars(chars):
    """同一行、緊鄰的字接成一塊；中間空超過半個字就分開（不同欄）。"""
    lines = []
    for item in sorted(chars, key=lambda c: (c[1] + c[3]) / 2):
        middle, size = (item[1] + item[3]) / 2, item[3] - item[1]
        if lines and abs(middle - lines[-1][0]) < size * .4:
            lines[-1][1].append(item)
        else:
            lines.append((middle, [item]))
    words = []
    for _, line in lines:
        current = None
        for left, top, right, bottom, char in sorted(line):
            if current and left - current["bbox"][2] < (bottom - top) * .45:
                box = current["bbox"]
                current["text"] += char
                current["bbox"] = [box[0], min(box[1], top), max(box[2], right), max(box[3], bottom)]
            else:
                current = {"text": char, "bbox": [left, top, right, bottom]}
                words.append(current)
    return words


def read_words(image):
    """讀出整張圖的字塊 [{text, bbox}]；太長就切段讀，座標換回整張圖的位置。"""
    if image.height <= WHOLE_LIMIT:
        return _recognize(image)
    words, top = [], 0
    while True:
        bottom = min(image.height, top + SLICE_HEIGHT)
        last = bottom >= image.height
        # 重疊區對半分：中心落在自己這一半的字才收，所以不會漏也不會重複
        low = top + SLICE_OVERLAP / 2 if top else 0
        high = image.height + 1 if last else bottom - SLICE_OVERLAP / 2
        for word in _recognize(image.crop((0, top, image.width, bottom))):
            left, y1, right, y2 = word["bbox"]
            if low <= top + (y1 + y2) / 2 < high:
                words.append({**word, "bbox": [left, y1 + top, right, y2 + top]})
        if last:
            return words
        top = bottom - SLICE_OVERLAP


def _recognize(image):
    try:
        return ocr_engines.recognize(image, "rapidocr")
    except RuntimeError:
        raise ScreenshotError("系統的文字辨識暫時有問題，請稍後再試，或改用貼上表格。") from None


def _read_again(image, box):
    """把一小塊裁下來放大兩倍再讀，座標換回原圖。第一次漏掉的小字或整格常常這樣就讀得到。"""
    left, top, right, bottom = (int(max(0, box[0])), int(max(0, box[1])), int(min(image.width, box[2])), int(min(image.height, box[3])))
    if right - left < 8 or bottom - top < 8:
        return []
    part = image.crop((left, top, right, bottom))
    words = _recognize(part.resize((part.width * 2, part.height * 2)))
    return [{"text": clean(w["text"]), "bbox": [w["bbox"][0] / 2 + left, w["bbox"][1] / 2 + top,
                                                w["bbox"][2] / 2 + left, w["bbox"][3] / 2 + top]} for w in words]


def reject_id_card(words):
    text = "".join(clean(word["text"]) for word in words)
    if any(word in text for word in ID_WORDS):
        raise ScreenshotError("這張看起來是身分證或健保卡。證件上有個資，請不要上傳。")


# ---- 缺曠合計表 ----

def _middle(word):
    return (word["bbox"][1] + word["bbox"][3]) / 2


def _same_line(words, anchor):
    height = max(anchor["bbox"][3] - anchor["bbox"][1], 1)
    return [word for word in words if abs(_middle(word) - _middle(anchor)) < height * .6]


def _label_columns(line):
    """表頭每個假別的水平中心；兩個假別被讀成同一塊時照字數比例估位置。"""
    columns = {}
    for word in line:
        text = clean(word["text"])
        left, _, right, _ = word["bbox"]
        for label in attendance.ABSENCE_LABELS:
            index = text.find(label)
            if index >= 0 and label not in columns:
                columns[label] = left + (index + len(label) / 2) / len(text) * (right - left)
    # 表頭有字讀錯（例如「曠」讀成別的字）：學校表格的假別順序固定，
    # 左右相鄰的假別都認得、中間剛好只有一塊認不出的字，就是它
    unknown = [(w["bbox"][0] + w["bbox"][2]) / 2 for w in line if not clean(w["text"]).startswith("項目")
               and not any(label in clean(w["text"]) for label in attendance.ABSENCE_LABELS)]
    start = min((w["bbox"][2] for w in line if clean(w["text"]).startswith("項目")), default=0)
    labels = attendance.ABSENCE_LABELS
    for index, label in enumerate(labels[:-1]):
        before = start if index == 0 else columns.get(labels[index - 1])
        after = columns.get(labels[index + 1])
        if label in columns or before is None or after is None:
            continue
        between = [x for x in unknown if before < x < after]
        if len(between) == 1:
            columns[label] = between[0]
    return columns


def _digits(text):
    text = clean(text).translate(str.maketrans("OoＯ〇○", "00000"))
    return text if re.fullmatch(r"[0-9]{1,4}", text) else ""


def _cell_values(image, words, anchor, columns):
    """合計那一列：每個數字放到最近的假別；沒讀到的格子裁下來單獨再讀一次。"""
    ordered = sorted(columns.items(), key=lambda item: item[1])
    pitch = min((b[1] - a[1] for a, b in zip(ordered, ordered[1:])), default=80)
    values = {}

    def place(line):
        for word in line:
            left, _, right, _ = word["bbox"]
            number = _digits(word["text"])
            if not number or (left + right) / 2 < anchor["bbox"][2]:
                continue
            covered = [label for label, x in ordered if left <= x <= right]
            if len(covered) > 1:   # 好幾格被讀成一塊：位數剛好相同才拆，不然留白請學生填
                if len(covered) == len(number):
                    for label, digit in zip(covered, number):
                        values.setdefault(label, digit)
                continue
            label, x = min(ordered, key=lambda item: abs(item[1] - (left + right) / 2))
            if abs(x - (left + right) / 2) < pitch * .6:
                values.setdefault(label, number)

    place(_same_line(words, anchor))
    top, bottom = anchor["bbox"][1], anchor["bbox"][3]
    margin = (bottom - top) * .25
    if len(values) < len(ordered):
        place(_read_again(image, (anchor["bbox"][2], top - margin, image.width, bottom + margin)))
    for label, x in ordered:
        if label in values:
            continue
        for half in (.42, .3):   # 第二次裁窄一點，避開格線
            box = [max(0, x - pitch * half), max(0, top), min(image.width, x + pitch * half), min(image.height, bottom)]
            cell = image.crop([int(v) for v in box])
            if cell.width < 4 or cell.height < 4:
                continue
            try:
                found = ocr_engines.recognize_rapidocr_line(cell)
            except RuntimeError:
                found = None
            number = _digits(found[0]) if found else ""
            if number and (found[1] or 0) >= .6:
                values[label] = number
                break
    return values


def _add_missing_totals(words, anchors):
    """「合計」兩個字沒偵測到（真實截圖遇過），但表頭正下方有一排數字：補一個位置，讓後面照常讀那一列。"""
    result = []
    for index, anchor in enumerate(anchors):
        result.append(anchor)
        following = anchors[index + 1]["text"] if index + 1 < len(anchors) else ""
        if not clean(anchor["text"]).startswith("項目") or clean(following).startswith("合計"):
            continue
        left, top, right, bottom = anchor["bbox"]
        height = bottom - top
        numbers = [w["bbox"] for w in words if _digits(w["text"]) and w["bbox"][0] >= right
                   and bottom - height * .3 < _middle(w) < bottom + height * 1.5]
        if len(numbers) >= 3:
            result.append({"text": "合計", "bbox": [left, min(b[1] for b in numbers), right, max(b[3] for b in numbers)]})
    return result


def attendance_owner_notes(text, student_no, from_image=False):
    """缺曠資料上有印學號就要和帳號相同；學校的缺曠頁通常沒有印，只能提醒學生自己確認。"""
    found = re.findall(r"學號[:：]?([0-9]{9})(?![0-9])", clean(text))
    if not found and "學號" in clean(text):      # 學號在表頭、數字在下一列
        found = _STUDENT_NO.findall(text)
    if not found:
        return ["這份資料上沒有學號，系統分不出是誰的，請確認是自己的資料。"]
    if student_no and student_no not in found:
        if from_image and any(sum(a != b for a, b in zip(number, student_no)) == 1 for number in found):
            return ["截圖上的學號和帳號差一個數字，可能是電腦讀錯，請確認是自己的資料。"]
        raise ScreenshotError("這份資料上的學號和目前帳號不一樣，請確認是自己的資料。")
    return []


def pdf_as_one_image(content):
    """掃描的 PDF 沒有文字，把每頁接成一張長圖再辨識。"""
    images = _pdf_images(content)
    if len(images) > MAX_SCAN_PAGES:
        raise ScreenshotError(f"掃描的 PDF 請在 {MAX_SCAN_PAGES} 頁以內，或改用學校網頁「另存為 PDF」。")
    if len(images) == 1:
        return images[0]
    whole = Image.new("RGB", (max(i.width for i in images), sum(i.height for i in images)), "white")
    top = 0
    for image in images:
        whole.paste(image, (0, top))
        top += image.height
    return whole


_TERM_RANGE = re.compile(r"學年期[^0-9]{0,6}([0-9]{3}[12])(?:[^0-9]{0,6}至[^0-9]{0,6}([0-9]{3}[12]))?")


def read_attendance(image, student_no=None):
    """讀一張單一學期的缺曠查詢截圖。回傳 (row, unread)：row 給核對頁預填，unread 是沒讀到的格子名稱。
    row 裡沒有學年度，代表截圖沒拍到學年期，核對頁要請學生確認不是好幾個學期的加總。"""
    words = read_words(image)
    reject_id_card(words)
    anchors = sorted((w for w in words if clean(w["text"]).startswith(("項目", "合計"))), key=_middle)
    anchors = _add_missing_totals(words, anchors)
    ordered = sorted(words, key=lambda w: (_middle(w), w["bbox"][0]))
    text = "".join(clean(word["text"]) for word in ordered)
    if "獎懲" in text and "事由" in text:
        raise ScreenshotError(AWARD_FILE_MESSAGE)
    # 學號不同就在這裡擋下
    attendance_owner_notes(" ".join(word["text"] for word in ordered), student_no, from_image=True)
    if len({term for found in _TERM_RANGE.finditer(_reading_order(words)) for term in found.groups() if term}) > 1:
        raise ScreenshotError("這份資料有不只一個學期，數字會混在一起。請一個學期傳一份：起訖學年期選同一學期，再截圖或另存 PDF。")

    row, unread, columns, prefix = {}, [], {}, ""
    for anchor in anchors:
        kind = clean(anchor["text"])
        line = _same_line(words, anchor)
        if kind.startswith("項目"):
            columns = _label_columns(line)
            if len(columns) < len(attendance.ABSENCE_LABELS):   # 表頭有整塊沒偵測到：放大再讀一次補上
                left, top, right, bottom = anchor["bbox"]
                again = _read_again(image, (right, top - 5, image.width, bottom + 5))
                columns = {**_label_columns([anchor, *again]), **columns}
            above = "".join(clean(w["text"]) for w in ordered if _middle(w) < _middle(anchor))
            prefix = attendance.EXCEPTION_PREFIX if "實習、調補課" in above or "實習調補課" in above else ""
        elif len(columns) >= 3:
            if anchor["bbox"][3] >= image.height - 3:   # 數字被切掉一半會讀成別的數字（實測 28 讀成 80），不能收
                raise ScreenshotError("「合計」那一列被截到一半，數字可能會讀錯。請往下多截一點，再上傳一次。")
            values = _cell_values(image, words, anchor, columns)
            name = "實習、調補課：" if prefix else ""
            for label in attendance.ABSENCE_LABELS:
                if prefix + label in row:       # 同一種合計出現第二次：多半是兩個學期接在一起
                    raise ScreenshotError("這份資料有兩張同樣的合計表，分不出是哪一個學期。請一個學期傳一份。")
                if label in values:
                    row[prefix + label] = values[label]
                else:
                    unread.append(name + label)
            columns = {}
    if not row:
        raise ScreenshotError("找不到「項目」和「合計」那兩列，這張看起來不是缺曠記錄，或截圖沒有截到合計表。"
                              "請把畫面底部的合計表一起截進來，或改用貼上表格。")
    if not any(key.startswith(attendance.EXCEPTION_PREFIX) for key in row):
        unread.append("實習、調補課那張表（整張沒截到或沒讀到）")

    for label, pattern in ((attendance.HOURS_LABELS[0], r"1/3總時數[為:：]*([0-9]{1,4})節"),
                           (attendance.HOURS_LABELS[1], r"至今缺課總時數[為:：]*([0-9]{1,4})節")):
        match = re.search(pattern, _reading_order(words))
        if match:
            row[label] = match.group(1)
        else:
            unread.append(label)
    match = _TERM_RANGE.search(_reading_order(words))
    if match:
        start = match.group(1)
        row[attendance.YEAR], row[attendance.TERM] = int(start[:3]), int(start[3])
    return row, unread


def _reading_order(words):
    """照一行一行的順序接成一串字（同一行左到右）。"""
    from app.services.absence_reader import tokens_to_text
    return clean(tokens_to_text(words))


# ---- 獎懲表 ----

AWARD_NAMES = ("嘉獎", "小功", "大功", "警告", "小過", "大過", "申誡")
_DATE = re.compile(r"((?:19|20)[0-9]{2})[/.\-]([0-9]{1,2})[/.\-]([0-9]{1,2})")
_STUDENT_NO = re.compile(r"(?<![0-9])([0-9]{9})(?![0-9])")


def read_awards(images, student_no, page_words=None):
    """page_words 是 pdf_page_words() 的結果；那一頁有文字就用它，沒有才看圖辨識。
    讀「查歷年獎懲」截圖。回傳 (rows, notes)；rows 和貼上表格的格式相同，notes 是要告訴學生的話。"""
    rows, broken, unsure, numbers = [], 0, 0, []
    page_words = page_words or [None] * len(images)
    all_words = [ready or read_words(image) for image, ready in zip(images, page_words)]
    joined = [word for words in all_words for word in words]
    reject_id_card(joined)
    text = "".join(clean(word["text"]) for word in joined)
    if "缺曠" in text and "獎懲" not in text:
        raise ScreenshotError("這份看起來是缺曠記錄，不是獎懲記錄。請到左邊選單「缺曠記錄」上傳。")
    revoked_left = None
    for image, words, ready in zip(images, all_words, page_words):
        if ready:
            revoked_left = _revoked_column(ready) or revoked_left   # 第二頁起沒有表頭，沿用前一頁的位置
        for row in (_pdf_award_rows(ready, revoked_left) if ready else _award_rows(image, words)):
            numbers += row.pop("numbers")
            if not (row["date"] and row["name"] and row["reason"]):
                broken += 1
                continue
            unsure += row.pop("count_unsure")
            rows.append(row)
    if not rows:
        raise ScreenshotError("找不到獎懲日期、名稱和事由，這張看起來不是獎懲記錄，或圖片太模糊、轉橫了。"
                              "請重新截圖，或改用上面的貼上表格。")
    notes = []
    if student_no and numbers and student_no not in numbers:
        common = max(set(numbers), key=numbers.count)
        if sum(a != b for a, b in zip(common, student_no)) >= 2 or len(common) != len(student_no):
            raise ScreenshotError("截圖上的學號和目前帳號不一樣，請確認截的是自己的資料。")
        notes.append("截圖上的學號和帳號差一個數字，可能是電腦讀錯，請確認是自己的資料。")
    elif not numbers:
        notes.append("截圖上沒有讀到學號，請確認是自己的資料。")
    if broken:
        notes.append(f"有 {broken} 列讀不清楚，沒有放進下面的表格。請對照原圖，這幾列改用貼上表格匯入。")
    if unsure:
        notes.append(f"有 {unsure} 列的數量沒有讀到，先當作 1 次，請對照原圖。")
    return rows, notes


def _revoked_column(words):
    """「銷過」欄的左邊界；欄位窄時兩個字會上下排，所以只認「銷」開頭、在「獎懲事由」右邊的。"""
    header = next((w for w in words if clean(w["text"]) == "獎懲事由"), None)
    found = next((w for w in words if header and clean(w["text"]) in ("銷過", "銷")
                  and w["bbox"][0] > header["bbox"][2] and abs(_middle(w) - _middle(header)) < 60), None)
    return found["bbox"][0] - 3 * (found["bbox"][3] - found["bbox"][1]) if found else None


def _pdf_award_rows(words, revoked_left):
    """PDF 內建文字的獎懲表：每列用「日期」定位，同一行往右依序是名稱、數量、事由；事由換行的字併回同一列。
    只用讀到的字，不看圖、不猜。"""
    words = [{**word, "text": clean(word["text"])} for word in words if clean(word["text"])]
    lines = []
    for mark in sorted((w for w in words if _DATE.fullmatch(w["text"])), key=_middle):
        y, height = _middle(mark), mark["bbox"][3] - mark["bbox"][1]
        same = sorted((w for w in words if abs(_middle(w) - y) < height * .4), key=lambda w: w["bbox"][0])
        right = [w for w in same if w["bbox"][0] > mark["bbox"][2]]
        name = next((w for w in right if w["text"] in AWARD_NAMES), None)
        count = next((w for w in right if name and w["bbox"][0] > name["bbox"][2]
                      and re.fullmatch(r"[0-9]{1,2}", w["text"])), None)
        lines.append({"y": y, "height": height, "date": mark, "name": name, "count": count, "reason": [], "revoked": [],
                      "numbers": [n for w in same for n in _STUDENT_NO.findall(w["text"])]})
    if not lines:
        return []
    edge = max((line["count"] or line["name"] or line["date"])["bbox"][2] for line in lines)
    rest = [w for w in words if w["bbox"][0] > edge]
    first = lines[0]
    if any("獎懲事由" in w["text"] for w in rest):   # 表頭（可能排成兩行）不是事由
        top = max(_middle(w) for w in rest if "獎懲事由" in w["text"])
        rest = [w for w in rest if _middle(w) > top + first["height"] * .9]
    # 事由換行時，學校表格是上下置中：會有字在日期那一行的上面；都沒有就是靠上對齊，換行的字都算上面那一列的
    centred = any(_middle(w) < first["y"] - first["height"] * .3 for w in rest) or any(
        0 < line["y"] - _middle(w) < line["height"] * 1.1 and line["y"] - _middle(w) > line["height"] * .3
        for line in lines for w in rest)
    for word in rest:
        if centred:
            line = min(lines, key=lambda item: abs(item["y"] - _middle(word)))
        else:
            line = next((x for x in reversed(lines) if x["y"] - x["height"] * .3 <= _middle(word)), first)
        line["revoked" if revoked_left is not None and word["bbox"][0] >= revoked_left else "reason"].append(word)
    rows = []
    for line in lines:
        order = {key: "".join(w["text"] for w in sorted(line[key], key=lambda w: (round(_middle(w)), w["bbox"][0])))
                 for key in ("reason", "revoked")}
        rows.append({"date": "{}/{:0>2}/{:0>2}".format(*_DATE.fullmatch(line["date"]["text"]).groups()),
                     "name": line["name"]["text"] if line["name"] else "",
                     "count": int(line["count"]["text"]) if line["count"] and int(line["count"]["text"]) else 1,
                     "count_unsure": not line["count"], "reason": order["reason"], "revoked": order["revoked"][:50],
                     "numbers": line["numbers"]})
    return rows


def _award_rows(image, words):
    words = [{**word, "text": clean(word["text"])} for word in words if clean(word["text"])]
    header = next((w for w in words if "獎懲事由" in w["text"]), None)
    revoked_header = next((w for w in words if header and w["text"] in ("銷過", "銷")
                           and abs(_middle(w) - _middle(header)) < 60 and w["bbox"][0] > header["bbox"][2]), None)
    if header:
        edge = max(w["bbox"][3] for w in (header, revoked_header) if w)
        words = [w for w in words if _middle(w) > edge]

    # 一列的記號：日期、學號或獎懲名稱。少了日期也要認得出有這一列，事由才不會併到隔壁列
    marks = sorted((w for w in words if _DATE.search(w["text"]) or _STUDENT_NO.search(w["text"])
                    or w["text"] in AWARD_NAMES), key=_middle)
    lines = []
    for mark in marks:
        height = mark["bbox"][3] - mark["bbox"][1]
        if lines and _middle(mark) - lines[-1]["y"] < height * .6:
            lines[-1]["words"].append(mark)
        else:
            lines.append({"y": _middle(mark), "height": height, "words": [mark]})
    if not lines:
        return []

    # 表頭常常置中、事由靠左（12-28 實測：只看表頭會把短的事由整列丟掉），所以兩個位置取比較左邊的
    lefts = [left for left in (header and header["bbox"][0], _guess_reason_left(words, lines)) if left is not None]
    reason_left = min(lefts) if lefts else None
    if reason_left is None:
        return []
    slack = lines[0]["height"] * .6
    revoked_left = revoked_header["bbox"][0] - slack if revoked_header else None
    for line in lines:
        line.update(left=[], reason=[], revoked=[])
    for word in words:
        line = min(lines, key=lambda item: abs(item["y"] - _middle(word)))
        left, _, right, _ = word["bbox"]
        if revoked_left is not None and (left + right) / 2 > revoked_left and left > revoked_left - slack:
            line["revoked"].append(word)
        elif revoked_left is None and left > reason_left + slack and re.fullmatch(r"[已]?銷過?.{0,4}", word["text"]):
            line["revoked"].append(word)
        elif left >= reason_left - slack:
            line["reason"].append(word)
        elif abs(_middle(word) - line["y"]) < line["height"] * .6:
            line["left"].append(word)
    return [_award_row(image, line, reason_left, revoked_left or image.width) for line in lines]


def _guess_reason_left(words, lines):
    """截圖沒截到表頭時，用每一列「名稱」右邊第一塊長字的位置當作事由欄。"""
    lefts = []
    for line in lines:
        name = next((w for w in line["words"] if w["text"].endswith(AWARD_NAMES)), None)
        if name:
            right = [w["bbox"][0] for w in words if w["bbox"][0] > name["bbox"][2] and len(w["text"]) >= 4
                     and abs(_middle(w) - line["y"]) < line["height"] * 1.2]
            if right:
                lefts.append(min(right))
    return sorted(lefts)[len(lefts) // 2] if lefts else None


def _award_row(image, line, reason_left, reason_right):
    left = sorted(line["left"], key=lambda w: w["bbox"][0])
    text = " ".join(w["text"] for w in left)
    date, name = _DATE.search(text), re.search("|".join(AWARD_NAMES), text)
    if not (date and name):
        # 日期或名稱沒讀好：只裁這一列的左半邊再讀一次，還是不行就回報讀不清楚，不猜
        again = _read_again(image, (0, line["y"] - line["height"] * .9, reason_left, line["y"] + line["height"] * .9))
        again.sort(key=lambda w: w["bbox"][0])
        second = " ".join(w["text"] for w in again)
        if _DATE.search(second) and re.search("|".join(AWARD_NAMES), second):
            left, text = again, second
            date, name = _DATE.search(text), re.search("|".join(AWARD_NAMES), text)
    count = re.search(r"^\s*([0-9]{1,2})(?![0-9])", text[name.end():]) if name else None
    if name and not count:
        # 單獨一個數字常常偵測不到：把名稱和事由中間那一格裁下來單獨讀
        start = max(w["bbox"][2] for w in left if re.search("|".join(AWARD_NAMES), w["text"])) if any(
            re.search("|".join(AWARD_NAMES), w["text"]) for w in left) else None
        if start and reason_left - start > 8:
            cell = image.crop((int(start), int(line["y"] - line["height"] * .7), int(reason_left), int(line["y"] + line["height"] * .7)))
            try:
                found = ocr_engines.recognize_rapidocr_line(cell)
            except RuntimeError:
                found = None
            count = re.fullmatch(r"([0-9]{1,2})", _digits(found[0])) if found else None
    if date and name and not line["reason"]:
        line["reason"] = _read_again(image, (reason_left - 8, line["y"] - line["height"] * .9, reason_right, line["y"] + line["height"] * .9))
    order = sorted(line["reason"], key=lambda w: (round(_middle(w) / max(line["height"] * .8, 1)), w["bbox"][0]))
    return {
        "date": "{}/{:0>2}/{:0>2}".format(*date.groups()) if date else "",
        "name": name.group() if name else "",
        "count": int(count.group(1)) if count and int(count.group(1)) else 1,
        "count_unsure": not count,
        "reason": "".join(w["text"] for w in order),
        "revoked": "".join(w["text"] for w in sorted(line["revoked"], key=_middle))[:50],
        "numbers": _STUDENT_NO.findall(text),
    }
