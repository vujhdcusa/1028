"""各校報名限制的原文與截圖（2026-12-20）。用 PyMuPDF 在簡章裡找到那一句，抄下原文、裁下那一段。

    python scripts/build_application_limits.py --brochures <放簡章 PDF 的資料夾>   重做 app/content/application_limits.json
    python scripts/build_application_limits.py --job <工作內容.json>            網站「一鍵更新」用，一次做一本

要加一條規定：在 RULES、EXAMS 或 NOTES 加一行，找不到那句原文就會停下來，不會寫進沒有根據的規定。不上網、不用 AI。
"""
import argparse
import hashlib
import io
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
IMAGES = ROOT / "app" / "static" / "img" / "prospectus"
OUTPUT = ROOT / "app" / "content" / "application_limits.json"

# (學年度, 學校, 管道, 最多幾個, 單位, 簡章原文的句型, 補充範圍)
RULES = (
    (115, "國立雲林科技大學", "day", 1, "系", r"考生僅能就本校二技企業管理系或資訊管理系擇一系報考,不得重覆報考", ""),
    (115, "國立臺北商業大學", "day", 2, "系", r"考生得報考本校至多2系", ""),
    (115, "國立臺中科技大學", "day", 2, "系", r"考生報名本校最多得選填2個系\(班\)", ""),
    (115, "國立虎尾科技大學", "day", 2, "系", r"考生得報考本校至多2系", ""),
    (115, "致理科技大學", "day", 2, "系", r"考生可同時選擇報名本校2個系別", ""),
    (115, "國立高雄餐旅大學", "day+night", 2, "系", r"共4系別,每名考生最多可報考2系別", "這所學校二技日間部和進修部合計"),
    (115, "中華醫事科技大學", "day", 1, "系", r"考生僅能選擇本校的一個系報名", ""),
    (115, "中華醫事科技大學", "night", 1, "系", r"學生限擇一科系報名", ""),
    (115, "正修科技大學", "night", 1, "系", r"考生僅能報名一班別一系別", ""),
    (115, "建國科技大學", "night", 1, "系", r"每位甄選生限報名一系", ""),
    (115, "吳鳳科技大學", "night", 1, "系", r"限選一系組報名", ""),
    (115, "美和科技大學", "night", 1, "系", r"報名系/班別\(限擇一系/班\)", ""),
    (115, "國立虎尾科技大學", "night", 3, "系", r"考生得報考本校至多3系", ""),
    (115, "輔英科技大學", "night", 3, "志願", r"依志願選填1至3個系\(組\)", ""),
    (115, "大仁科技大學", "night", 3, "志願", r"報考系別\(最多可填3個志願\)", ""),
    (115, "中信科技大學", "night", 3, "志願", r"依志願填寫報名系組志願順序,最多填寫三個志願", ""),
    (115, "崑山科技大學", "night", 3, "志願", r"考生可選填3個志願", ""),
    (115, "國立臺北藝術大學", "transfer", 1, "系", r"考生僅可擇一學系報考,不得跨考", ""),
    (115, "靜宜大學", "transfer", 1, "系", r"每一考生只限報名一個系", ""),
    (115, "國立成功大學", "transfer", 1, "系", r"本轉學甄試招生只限報考一學系組", ""),
    (115, "國立高雄餐旅大學", "transfer", 1, "系", r"每名考生限報考一系\(學位學程\)", ""),
    (115, "建國科技大學", "transfer", 1, "系", r"每位考生只能報名其中一個系科", ""),
    (115, "國立臺中科技大學", "transfer", 1, "系", r"每名考生限報考同學制同年級中一個系\(班/學位學程\)", "這所學校同一學制、同一年級的轉學考"),
    (115, "國立嘉義大學", "transfer", 1, "系", r"以報考一個年級、一學系\(組\)為限", ""),
    (115, "僑光科技大學", "transfer", 1, "系", r"每位考生限報考同年級中一系別\(日間部或進修部須擇一報名\)", "這所學校同一年級的轉學考"),
    (115, "臺北城市科技大學", "transfer", 1, "系", r"考生限報考單一學制、單一年級,.{0,4}並擇一系\(組\)、學程", ""),
    (115, "崑山科技大學", "transfer", 1, "系", r"考生可擇一系\(組、學位學程\)、部別及年級報名", ""),
    (115, "中華醫事科技大學", "transfer", 1, "志願", r"以一個志願為限", ""),
    (115, "文藻外語大學", "transfer", 2, "系", r"每人報名上限為2系\(科\)", ""),
    (115, "輔英科技大學", "transfer", 2, "系", r"考生每人至多報名2系\(科\)", ""),
    (115, "國立臺南藝術大學", "transfer", 2, "學程", r"考生至多可選擇二學程,但須進行志願排序", ""),
    (115, "宏國德霖科技大學", "transfer", 2, "志願", r"考生至少填寫1個志願,最多2個志願", ""),
    (115, "慈濟大學", "transfer", 3, "系", r"各年級報考學系組數以3系組為限", "這所學校每個年級的轉學考"),
    (115, "弘光科技大學", "transfer", 3, "系", r"每位考生至多可報名本校3個系科、組別", ""),
    (115, "國立中山大學", "transfer", 3, "系", r"考生至多可同時報考3個學系年級", ""),
    (115, "國立金門大學", "transfer", 3, "系", r"每位考生不受一學系之限制,但最高可同時報考三個學系\(年級\)為限", ""),
    (115, "世新大學", "transfer", 3, "系", r"每位考生最多可報考三個學系組", ""),
    (115, "台南應用科技大學", "transfer", 3, "志願", r"至多以三個志願為限,不得跨類選填志願", "這所學校同一個招生類別的轉學考"),
    (115, "聖約翰科技大學", "transfer", 4, "志願", r"考生報名時就報名表中至多選填4個志願", ""),
)

NEED = "要有當年度的二技統測成績才能報這個系。"
# (學年度, 學校, 哪些系 only／except（channel 沒寫就是日間部）, 說明, 簡章原文的句型)
EXAMS = (
    (115, "國立臺北商業大學", {"except": ["創意科技與產品設計系", "商業設計管理系"]}, NEED + "而且每一科都不能是 0 分。",
     r"凡取得下列學歷資格之一,並已參加「115學年度二技統一入學測驗」取得測驗成績,且各科測驗分數不為0分"),
    (115, "國立雲林科技大學", {}, NEED, r"並已參加「115學年度二技統一入學測驗」取得測驗成績,且測驗總分數不為0分"),
    (115, "國立臺灣科技大學", {}, NEED + "國文、英文都要達到簡章規定的均標。",
     r"須先參加「115學年度科技校院二年制統一入學測驗」取得測驗成績,且測驗國文、英文科目成績皆須達該科「共同科目\(全國考生不分類別\)均標」"),
    (115, "國立高雄科技大學", {"only": ["模具工程系"]}, NEED, r"報考本系之考生,除具備學歷\(力\)資格條件,並須參加「115學年度科技校院二年制統一入學測驗」取得測驗成績"),
    (115, "國立高雄科技大學", {"only": ["應用英語系"]}, NEED, r"應用英語系於第一校區授課。二、報考本系之考生,除具備學歷\(力\)資格條件,並須參加「115學年度科技校院二年制統一入學測驗」取得測驗成績"),
    (115, "國立高雄科技大學", {"only": ["應用日語系"]}, NEED, r"應用日語系於第一校區授課。二、報考本系之考生,除具備學歷\(力\)資格條件,並須參加「115學年度科技校院二年制統一入學測驗」取得測驗成績"),
    (115, "國立臺中科技大學", {"only": ["護理系"]}, NEED + "要考護理類。", r"護理系限具有專科以上學校護理科\(含護理助產科\)畢業,並已參加「115學年度二技統一入學測驗」,取得護理類測驗成績"),
    (115, "亞東科技大學", {"only": ["護理系"]}, NEED + "要考護理類。", r"必須先參加「115學年度科技校院二年制統一入學測驗」,並取得護理類測驗成績"),
    (115, "慈濟大學", {"only": ["護理"]}, NEED + "要考護理類。", r"必須先參加「115學年度科技校院二年制統一入學測驗」,並取得護理類測驗成績"),
    (115, "弘光科技大學", {"only": ["護理系"]}, NEED + "要考護理類。", r"必須先參加「115學年度科技校院二年制統一入學測驗」.{0,30},並取得護理類測驗成績"),
    (115, "輔英科技大學", {"only": ["護理系護理組(A組)"]}, NEED, r"護理系護理組A組報名資格須參加115學年度二技統一入學測驗"),
    (115, "輔英科技大學", {"only": ["護理系A組", "護理系(A組)", "護理系護理組(A組)"], "channel": "night"}, NEED,
     r"護理系A組報名資格須參加115學年度二技統一入學測驗"),
    (115, "中臺科技大學", {"only": ["護理系"]}, "護理系 A 組要有當年度二技統測的護理類成績；B 組沒有考的話，那一項算 0 分。",
     r"參加護理系\(A組\)招生之考生,必須參加115學年度二技統一入學測驗,並取得護理類測驗成績"),
)
# 沒有寫最多幾系、但寫了怎麼報的規定（2026-12-21）：只顯示原文，不拿來算有沒有超過
# (學年度, 學校, 管道, 給學生看的說明, 簡章原文的句型)
NOTES = (
    (115, "國立臺北商業大學", "night", "這所學校的二技進修部可以報 2 個系以上，簡章沒有寫最多幾系；每個系都要分開報名、分開繳報名費、分開上傳資料。",
     r"考生得報考2系以上系別,惟須分別繳費、分別報名及上傳報名相關資料"),
)
SKILL_TOTAL = r"符合甄審資格者,最多可報名5個校系\(組\)、學程為限"
SKILL_SCHOOLS = r"限報名1校系\(組\)、學程之學校一覽表學校代碼學校名稱(.+?)說明"


def norm(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))


def _letters(page):
    """一頁的每個字和它的位置；全形、半形統一，空白拿掉，才能拿原文去找。"""
    letters = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", ()):
            for span in line["spans"]:
                for char in span["chars"]:
                    letters.extend((letter, char["bbox"]) for letter in norm(char["c"]))
    return letters


def find(document, pattern):
    """第一個符合的地方：(第幾頁, 原文, 那幾個字的位置)；沒有回傳 None。"""
    for number, page in enumerate(document, start=1):
        match = re.search(pattern, norm(page.get_text()))
        if match:
            return number, match.group(), _boxes(page, match.group())
    return None


def _boxes(page, quote):
    letters = _letters(page)
    start = "".join(letter for letter, _ in letters).find(quote)
    return [box for _, box in letters[start:start + len(quote)]] if start >= 0 else []


def shot(page, boxes):
    """裁下那一句上下一小段，用淡黃色標出來，回傳 webp。"""
    import pymupdf
    from PIL import Image, ImageDraw
    top, bottom = min(box[1] for box in boxes), max(box[3] for box in boxes)
    if bottom - top > 260:                  # 換頁或分欄，圈出來的範圍不可靠
        return None
    clip = pymupdf.Rect(page.rect.x0, top - 46, page.rect.x1, bottom + 46) & page.rect
    zoom = 2
    pixels = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, alpha=False)
    image = Image.frombytes("RGB", (pixels.width, pixels.height), pixels.samples)
    layer = Image.new("RGB", image.size, "white")
    draw = ImageDraw.Draw(layer)
    for x0, y0, x1, y1 in boxes:
        draw.rectangle([(x0 - clip.x0) * zoom, (y0 - clip.y0) * zoom, (x1 - clip.x0) * zoom, (y1 - clip.y0) * zoom], fill="#ffe98a")
    from PIL import ImageChops
    stream = io.BytesIO()
    ImageChops.multiply(image, layer).save(stream, "WEBP", quality=72)
    return stream.getvalue()


def _entry(document, pattern, what, name, folder, prefix):
    found = find(document, pattern)
    if found is None:
        raise SystemExit(f"{what}：簡章裡找不到這句原文，請重新確認 {pattern}")
    number, quote, boxes = found
    picture = shot(document[number - 1], boxes) if boxes else None
    if picture:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.webp").write_bytes(picture)
    return {"quote": quote, "page": number, "image": f"{prefix}{name}.webp" if picture else None}


def build(brochures):
    import pymupdf
    index = json.loads((brochures / "index.json").read_text(encoding="utf-8"))
    def books(year, school, channel):
        words = {"day": "日間", "night": "進修部", "transfer": "插大"}
        return [book for book in index if book["id"] and book["year"] == year and any(
            row[0] == school and any(words[part] in row[2] for part in channel.split("+")) for row in book["programs"])]
    def make(year, school, channel, pattern):
        kept = []
        for book in books(year, school, channel):
            with pymupdf.open(brochures / f"{book['id']}.pdf") as document:
                if find(document, pattern):
                    kept.append(book)
        if not kept:
            raise SystemExit(f"{year} {school} {channel}：簡章裡找不到這句原文 {pattern}")
        others = [book for book in books(year, school, channel) if book not in kept]
        if others and "transfer" not in channel:        # 日間部、進修部用學校比對，每一本都要有同樣的規定
            raise SystemExit(f"{year} {school} {channel}：有一本簡章沒有這句，不能整所學校套用")
        name = "limit_" + hashlib.sha256(f"{year}|{school}|{channel}|{pattern}".encode()).hexdigest()[:12]
        with pymupdf.open(brochures / f"{kept[0]['id']}.pdf") as document:
            entry = _entry(document, pattern, f"{year} {school}", name, IMAGES, "img/prospectus/")
        return {"year": year, "school": school, "channels": channel.split("+"), **entry, "urls": [book["url"].split("#")[0] for book in kept]}
    limits = [{**make(year, school, channel, pattern), "max": most, "unit": unit, "scope": scope}
              for year, school, channel, most, unit, pattern, scope in RULES]
    exams = [{**make(year, school, who.get("channel", "day"), pattern), "only": who.get("only", []), "except": who.get("except", []),
              "text": text} for year, school, who, text, pattern in EXAMS]
    notes = [{**make(year, school, channel, pattern), "text": text} for year, school, channel, text, pattern in NOTES]
    skill = {}
    for book in index:
        if book["id"] and len(book["programs"]) > 20 and "jctv" in book["url"]:
            with pymupdf.open(brochures / f"{book['id']}.pdf") as document:
                total = _entry(document, SKILL_TOTAL, "技優", f"limit_skill_{book['year']}", IMAGES, "img/prospectus/")
                number, quote, boxes = find(document, SKILL_SCHOOLS)
                listed = re.search(SKILL_SCHOOLS, quote).group(1)
                one = _entry(document, re.escape(quote), "技優限報一校系", f"limit_skill_one_{book['year']}", IMAGES, "img/prospectus/")
            schools = [name.removeprefix("長庚學校財團法人") for name in re.findall(r"\d{3}([^\d]+)", listed)]
            skill[str(book["year"])] = {**total, "max": 5, "urls": [book["url"]], "one_only": {**one, "schools": schools}}
    OUTPUT.write_text(json.dumps({"checked": "2026-12-20", "skill": skill, "exams": exams, "limits": limits, "notes": notes,
                                  # 讀過的簡章（含沒有寫上限的）；一鍵更新不用再下載一次
                                  "read": sorted({f"{book['url']}|{book['year']}" for book in index if book["id"] and not book["error"]})}, ensure_ascii=False, indent=1) + "\n",
                      encoding="utf-8")
    print(f"上限 {len(limits)} 條、統測資格 {len(exams)} 條、沒有上限的報名方式 {len(notes)} 條、技優 {len(skill)} 個學年度；沒有截圖的：",
          [row["school"] for row in limits + exams + notes if not row["image"]], {year: row["one_only"]["schools"] for year, row in skill.items()})


def run_job(path):
    """一鍵更新：{"pdf", "images", "name"} → 同一個資料夾的 <檔名>.out.json。"""
    import pymupdf
    from app.services.application_limits import scan
    job = json.loads(path.read_text(encoding="utf-8"))
    rows = []
    with pymupdf.open(job["pdf"]) as document:
        for row in scan([page.get_text() for page in document]):
            boxes = _boxes(document[row["page"] - 1], row["quote"])
            picture = shot(document[row["page"] - 1], boxes) if boxes else None
            name = f"limit_{job['name']}_{row['kind']}.webp"
            if picture:
                (Path(job["images"]) / name).write_bytes(picture)
            rows.append({**row, "image": name if picture else None})
    path.with_suffix(".out.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--brochures", type=Path)
    parser.add_argument("--job", type=Path)
    options = parser.parse_args()
    if options.job:
        run_job(options.job)
    elif options.brochures:
        build(options.brochures)
    else:
        parser.error("要給 --brochures 或 --job")
