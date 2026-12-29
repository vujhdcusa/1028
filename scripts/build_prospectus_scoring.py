"""產生「每個校系的配分表在簡章第幾頁」對照檔與截圖（2026-12-02 使用者決定：準備度改看簡章官方配分）。

步驟：
1. 從種子資料（app/content 的招生 CSV，與示範資料庫匯入順序相同）讀出所有已發布校系與評分項目。
2. 下載簡章 PDF（只下載 .edu.tw、一次一個、間隔 1 秒、逾時 30 秒；開頭不是 %PDF 的不採用）。
3. 每個校系在 PDF 裡找出同時有系名、評分項目與配分百分比的那一頁（抽不到文字的頁面用本機 RapidOCR）。
4. 裁出配分表那一塊存成 WebP，寫 app/content/prospectus_scoring.json。

用法：
    python scripts/build_prospectus_scoring.py                 # 全部做（已下載的 PDF 不重抓）
    python scripts/build_prospectus_scoring.py --only 208001 DAY-YT-IM   # 只重做指定校系
    python scripts/build_prospectus_scoring.py --skip-download          # 不連網，只用已下載的 PDF
PDF 預設放 instance/prospectus_pdfs/（不進版本控制）；可用 --pdf-dir 或環境變數 PROSPECTUS_PDF_DIR 指定。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time
import unicodedata
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "app" / "content"
OUTPUT_JSON = CONTENT / "prospectus_scoring.json"
IMAGE_DIR = ROOT / "app" / "static" / "img" / "prospectus"
SEED_FILES = (  # 與 app/demo.py 匯入順序相同：同代碼、同學年度以先匯入者為準
    "admission_seed_115.csv",
    "admission_demo_national_116.csv",
    "admission_demo_private_116.csv",
    "admission_demo_night_private_115.csv",
    "admission_demo_dayapply_115.csv",
    "admission_skill_115.csv",
)
TRANSFER_FILE = "admission_transfer_demo.csv"
USER_AGENT = "Mozilla/5.0 (compatible; prospectus-fetcher/1.0)"
LOCAL_COPIES = {  # 本機已有的官方簡章（學校網站下載的原檔），直接複製使用
    "https://examweb.yuntech.edu.tw/Exams/Docs/Exam_2/115/GenlReg.pdf": "國立雲林科技大學_115二技申請入學簡章.pdf",
    "https://admission.nutc.edu.tw/var/file/16/1016/img/3593/877266039.pdf": "國立臺中科技大學_115二技日間部申請入學簡章.pdf",
    "https://www2.nou.edu.tw/taipei/Document/DownloadFile?id=46840": "國立臺北商業大學_115二技日間部申請入學簡章.pdf",
}
LOCAL_SOURCE_DIR = Path(r"D:\democase\ai\school\public-sources\二技簡章_115日間部申請入學")
MAX_WIDTH = 1400
WEBP_QUALITY = 80


def default_pdf_dir():
    if os.environ.get("PROSPECTUS_PDF_DIR"):
        return Path(os.environ["PROSPECTUS_PDF_DIR"])
    root = ROOT
    if root.parent.name == ".worktrees":  # 在 git worktree 裡執行時，PDF 仍放主專案的 instance
        root = root.parent.parent
    return root / "instance" / "prospectus_pdfs"


# ---------------------------------------------------------------- 1. 校系清單

def _url_from_note(note):
    match = re.search(r"https?://\S+", note or "")
    return match.group(0) if match else ""


def load_programs():
    programs = OrderedDict()
    for name in SEED_FILES:
        seen_here = set()
        with open(CONTENT / name, encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                key = f"{row['志願代碼']}|{int(row['學年度'])}"
                if key in programs and key not in seen_here:
                    continue
                seen_here.add(key)
                note = row["資料來源"]
                program = programs.setdefault(key, {
                    "code": row["志願代碼"], "year": int(row["學年度"]),
                    "school": row["學校"], "department": row["科系"],
                    "category": row.get("招生類別") or "",
                    "url": row.get("來源網址") or _url_from_note(note),
                    "note": note, "items": [], "extra": "",
                })
                program["items"].append((row["原始項目名稱"], int(row["加權百分比"])))
    with open(CONTENT / TRANSFER_FILE, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            key = f"{row['志願代碼'].strip()}|{int(row['學年度'])}"
            if key in programs:
                continue
            items = []
            if row["原始項目名稱"].strip():
                items.append((row["原始項目名稱"].strip(), int(row["加權百分比"])))
            programs[key] = {
                "code": row["志願代碼"].strip(), "year": int(row["學年度"]),
                "school": row["學校"], "department": row["科系"], "category": row["招生類別"],
                "url": row["簡章網址"], "note": row["出處"], "items": items,
                "extra": row["考試科目"],
            }
    return programs


# ---------------------------------------------------------------- 2. 下載

def url_hash(url):
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def load_index(pdf_dir):
    path = pdf_dir / "index.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save_index(pdf_dir, index):
    (pdf_dir / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")


def _record(index, url, path, origin):
    data = path.read_bytes()
    index[url] = {"url": url, "file": path.name, "size": len(data),
                  "sha256": hashlib.sha256(data).hexdigest(),
                  "downloaded_at": datetime.now().isoformat(timespec="seconds"),
                  "status": "ok", "origin": origin}


def download_all(urls, pdf_dir, refresh=False):
    import requests

    pdf_dir.mkdir(parents=True, exist_ok=True)
    index = load_index(pdf_dir)
    first = True
    for url in urls:
        if not url:
            continue
        path = pdf_dir / f"{url_hash(url)}.pdf"
        if not refresh and index.get(url, {}).get("status") in ("ok", "not_pdf", "failed", "not_edu") \
                and (index[url]["status"] != "ok" or path.exists()):
            continue
        if url in LOCAL_COPIES and (LOCAL_SOURCE_DIR / LOCAL_COPIES[url]).exists():
            shutil.copyfile(LOCAL_SOURCE_DIR / LOCAL_COPIES[url], path)
            _record(index, url, path, f"本機複製：{LOCAL_COPIES[url]}")
            save_index(pdf_dir, index)
            continue
        host = urlparse(url).hostname or ""
        if not host.endswith(".edu.tw"):
            index[url] = {"url": url, "status": "not_edu", "reason": "不是 .edu.tw 網域，不下載"}
            save_index(pdf_dir, index)
            continue
        if not first:
            time.sleep(1)
        first = False
        print("下載", url[:120], flush=True)
        try:
            response = requests.get(url, timeout=30, headers={"User-Agent": USER_AGENT})
            response.raise_for_status()
            data = response.content
        except Exception as exc:  # noqa: BLE001 - 記錄失敗原因，繼續下一個
            index[url] = {"url": url, "status": "failed", "reason": f"{type(exc).__name__}: {str(exc)[:160]}",
                          "downloaded_at": datetime.now().isoformat(timespec="seconds")}
            save_index(pdf_dir, index)
            continue
        if not data.startswith(b"%PDF"):
            ctype = response.headers.get("Content-Type", "")
            index[url] = {"url": url, "status": "not_pdf", "reason": f"簡章不是 PDF（{ctype or '未知格式'}），只附網址",
                          "downloaded_at": datetime.now().isoformat(timespec="seconds")}
            save_index(pdf_dir, index)
            continue
        path.write_bytes(data)
        _record(index, url, path, "下載")
        save_index(pdf_dir, index)
    return index


# ---------------------------------------------------------------- 3. 抽文字與找頁

def norm(text):
    # NFKC：簡章常把「工、文、金」等字存成康熙部首相容字，不轉換會對不到系名
    text = unicodedata.normalize("NFKC", text or "").replace("臺", "台")
    return re.sub(r"[\s　、，,。．·:：;；()（）\[\]【】「」『』/／\-－_]+", "", text)


_OCR = None


def _ocr_engine():
    global _OCR
    if _OCR is None:
        sys.path.insert(0, str(ROOT))
        from rapidocr import RapidOCR
        from app.services.document_analysis_service import RapidOcrEngine

        engine = RapidOcrEngine(tier="mobile")
        _OCR = RapidOCR(params=engine.build_params())
    return _OCR


class PageText:
    """一頁的文字與位置（PDF 座標）。words: [(x0, y0, x1, y1, text)]。"""

    def __init__(self, page_no, words, ocr=False):
        self.page_no = page_no
        self.words = words
        self.ocr = ocr
        self.text = unicodedata.normalize("NFKC", "\n".join(w[4] for w in words))
        self.flat = norm(self.text)


def _lines_from_pdf(page):
    words = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                if span["text"].strip():
                    words.append((*span["bbox"], span["text"]))
    return words


def _lines_from_ocr(page):
    import numpy as np
    import pymupdf

    zoom = 2.5
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
    image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if pix.n == 4:
        image = image[:, :, :3]
    output = _ocr_engine()(image)
    words = []
    if output.boxes is not None and output.txts:
        for box, text in zip(output.boxes.tolist(), output.txts):
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            words.append((min(xs) / zoom, min(ys) / zoom, max(xs) / zoom, max(ys) / zoom, text))
    return words


def load_pages(pdf_path, cache_dir):
    """回傳每頁的 PageText；OCR 結果存快取，重跑不用再辨識。"""
    import pymupdf

    cache = cache_dir / f"{pdf_path.stem}.pages.json"
    if cache.exists():
        data = json.loads(cache.read_text(encoding="utf-8"))
        return [PageText(i + 1, [tuple(w) for w in p["words"]], p["ocr"]) for i, p in enumerate(data)]
    doc = pymupdf.open(pdf_path)
    pages = []
    for i, page in enumerate(doc):
        words = _lines_from_pdf(page)
        ocr = False
        if len(norm("".join(w[4] for w in words))) < 40 and page.get_images():
            try:
                words = _lines_from_ocr(page)
                ocr = True
            except Exception as exc:  # noqa: BLE001 - OCR 環境壞掉時不中斷，該頁當作沒有文字
                print(f"  第 {i + 1} 頁 OCR 失敗：{type(exc).__name__}", flush=True)
        pages.append(PageText(i + 1, words, ocr))
    cache.write_text(json.dumps([{"words": p.words, "ocr": p.ocr} for p in pages], ensure_ascii=False),
                     encoding="utf-8")
    return pages


DEPT_SUFFIX = re.compile(r"(學系|學程|系|組|班)$")


def dept_keys(program):
    """系名可能寫法：完整、去掉括號、去掉「學系／系」字尾。"""
    name = program["department"]
    names = {name, re.sub(r"[（(].*?[)）]", "", name)}
    group = re.findall(r"[（(](.*?)[)）]", name)
    keys = set()
    for n in names:
        n = norm(n)
        if not n:
            continue
        keys.add(n)
        stripped = DEPT_SUFFIX.sub("", n)
        if len(stripped) >= 2:
            keys.add(stripped)
    return sorted(keys, key=len, reverse=True), [norm(g) for g in group if norm(g)]


def item_keys(item_name):
    """評分項目名稱取前幾個字比對，避免簡章斷行或標點差異對不到。"""
    n = norm(item_name)
    keys = [n]
    if len(n) > 6:
        keys.append(n[:6])
    if len(n) > 4:
        keys.append(n[:4])
    return keys


def weight_found(text, weight, strict=False):
    if re.search(rf"(?<![\d.]){weight}\s*(%|％|分)", text):
        return True
    return (not strict) and bool(re.search(rf"(?<![\d.]){weight}(?![\d.])", text))


def sub_weights(program):
    """插大校系只有一項「書面審查 100%」時，簡章通常列出細項比例（例如成績單 50%、自傳 25%），一起核對。"""
    items = program["items"]
    if len(items) != 1 or items[0][1] != 100:
        return []
    return [int(n) for n in re.findall(r"(?<!\d)(\d{1,2})\s*[%％]", program.get("extra") or "")]


def weights_on_page(program, text):
    """回傳（符合的項目數, 是否全部配分都在頁面上）。"""
    items = program["items"]
    if not items:
        return 0, None
    subs = sub_weights(program)
    if subs:
        ok = weight_found(text, 100, strict=True) or all(weight_found(text, w, strict=True) for w in subs)
        return (1 if ok else 0), ok
    hits = sum(1 for _, w in items if weight_found(text, w))
    return hits, hits == len(items)


def printed_page_hints(note):
    hints = []
    for m in re.finditer(r"第\s*([\d、,，及至～\-]+)\s*頁", note or ""):
        for n in re.findall(r"\d+", m.group(1)):
            hints.append(int(n))
    return hints


PRINTED_PAGE_PATTERNS = (re.compile(r"^[-－—]?\s*(\d{1,3})\s*[-－—]?$"), re.compile(r"^第\s*(\d{1,3})\s*頁"),
                         re.compile(r"^(\d{1,3})\s*/\s*\d{1,3}$"), re.compile(r"簡章\D{0,8}?(\d{1,3})\s*$"))


def _footer_numbers(page, page_height):
    """頁面最上或最下方單獨出現的數字（可能是印出的頁碼）；同一行被拆開的字（如「6」「4」）先接回去。"""
    edge = [w for w in page.words if not (w[1] < page_height * 0.90 and w[3] > page_height * 0.08)]
    lines = []
    for word in sorted(edge, key=lambda w: (round(w[1]), w[0])):
        if lines and abs(lines[-1][0] - word[1]) < 4:
            lines[-1][1].append(word)
        else:
            lines.append([word[1], [word]])
    texts = [w[4] for w in edge]
    texts += ["".join(w[4] for w in sorted(ws, key=lambda w: w[0])) for _, ws in lines]
    found = set()
    for text in texts:
        t = unicodedata.normalize("NFKC", text).strip()
        for pat in PRINTED_PAGE_PATTERNS:
            m = pat.search(t)
            if m:
                found.add(int(m.group(1)))
    return found


def printed_page_map(pages, page_heights):
    """整份簡章的頁碼與實際頁序通常差一個固定值；取最多頁符合的差值，只認符合這個差值的頁碼。"""
    from collections import Counter

    numbers = {p.page_no: _footer_numbers(p, page_heights[p.page_no - 1]) for p in pages}
    offsets = Counter(n - page_no for page_no, nums in numbers.items() for n in nums)
    result = {}
    for offset, count in offsets.most_common():
        if count < 3:
            break
        for page_no, nums in numbers.items():
            if page_no not in result and page_no + offset in nums:
                result[page_no] = page_no + offset
    return result


def transfer_grade(program):
    """插大校系代碼結尾 -2／-3 表示轉二年級或三年級；簡章常把兩個年級分在不同表格或不同列。"""
    m = re.search(r"-([23])$", program["code"])
    return {"2": "二", "3": "三"}[m.group(1)] if m and program["code"].startswith("TRF-") else None


def score_page(page, program):
    flat = page.flat
    keys, groups = dept_keys(program)
    dept_hit = next((k for k in keys if k in flat), None)
    score = 0.0
    if dept_hit:
        score += 3 + (1 if dept_hit == keys[0] else 0)
    if groups and any(g in flat for g in groups):
        score += 1
    elif groups and dept_hit:
        # 同系不同班別或組別（例如找「假日班」卻是「平日班」那頁）才扣分
        base = re.escape(re.sub(r"[（(].*?[)）]", "", program["department"]))
        others = [m.group(1) for m in re.finditer(base + r"\s*[（(]([^)）]{1,12})[)）]", page.text)]
        if others and not any(norm(o) in groups for o in others):
            score -= 3
    grade = transfer_grade(program)
    if grade and dept_hit:
        other = "三" if grade == "二" else "二"
        near = [m.group(1) for m in re.finditer(re.escape(dept_hit) + r".{0,12}?([二三])", flat)]
        if grade in near:
            score += 2
        elif other in near:
            score -= 2
    if re.fullmatch(r"\d{6}", program["code"]) and re.search(rf"(?<!\d){program['code']}(?!\d)", page.text):
        score += 3  # 技優甄審簡章每個校系都印志願代碼
    items = program["items"]
    item_hits = sum(1 for name, _ in items if any(k in flat for k in item_keys(name)))
    weight_hits, _ = weights_on_page(program, page.text)
    if items:
        strict = sum(1 for _, w in items if weight_found(page.text, w, strict=True))
        # 帶 % 或「分」的數字才算完整符合；只有裸數字（可能是頁碼、名額）只算一部分
        score += 3 * item_hits / len(items) + 4 * (strict + 0.4 * max(0, weight_hits - strict)) / len(items)
    subs = sub_weights(program)
    if subs:
        score += 4 * sum(1 for w in subs if weight_found(page.text, w, strict=True)) / len(subs)
    if not items or subs:  # 插大校系：考試科目或書審細項的字也算線索
        extra = [norm(x) for x in re.split(r"[、，,；;（）()\s\d%％〔〕]+", program.get("extra") or "") if len(norm(x)) >= 2]
        hits = sum(1 for x in extra[:8] if x in flat)
        score += min(hits, 4) * 0.5
    for word in ("配分", "比例", "佔", "占", "百分比", "評分", "成績計算", "審查項目", "總成績"):
        if word in flat:
            score += 0.3
    return score, dept_hit, item_hits, weight_hits


# ---------------------------------------------------------------- 4. 截圖

def _find_rects(page_text, keys):
    """在 words 裡找出包含任一關鍵字的文字位置。"""
    rects = []
    for x0, y0, x1, y1, text in page_text.words:
        t = norm(text)
        if any(k and (k in t or (len(t) >= 2 and t in k and len(t) >= len(k) * 0.6)) for k in keys):
            rects.append((x0, y0, x1, y1))
    return rects


def table_boxes(pdf_page, tol=3):
    """用頁面上的框線把表格分群（PyMuPDF 的 find_tables 需要 onnxruntime，這裡只用畫線資訊）。"""
    width, height = pdf_page.rect.width, pdf_page.rect.height
    boxes = []
    for path in pdf_page.get_drawings():
        r = path["rect"]
        if (r.width > width * 0.95 and r.height > height * 0.9) or (r.width < 1 and r.height < 1):
            continue
        boxes.append([r.x0, r.y0, r.x1, r.y1])
    merged = True
    while merged:
        merged = False
        out = []
        for box in boxes:
            for other in out:
                if box[0] <= other[2] + tol and other[0] <= box[2] + tol and box[1] <= other[3] + tol \
                        and other[1] <= box[3] + tol:
                    other[:] = [min(other[0], box[0]), min(other[1], box[1]),
                                max(other[2], box[2]), max(other[3], box[3])]
                    merged = True
                    break
            else:
                out.append(list(box))
        boxes = out
    return [tuple(b) for b in boxes if b[2] - b[0] > 50 and b[3] - b[1] > 20]


def horizontal_lines(pdf_page):
    """表格的橫線 y 座標（用來把裁切上緣對齊到該列的框線）。"""
    ys = []
    for path in pdf_page.get_drawings():
        for item in path["items"]:
            if item[0] == "l" and abs(item[1].y - item[2].y) < 1 and abs(item[1].x - item[2].x) > 20:
                ys.append(item[1].y)
            elif item[0] == "re" and item[1].height < 2 and item[1].width > 20:
                ys.append(item[1].y0)
    return sorted(set(round(y, 1) for y in ys))


def _inside(rect, box, pad=2):
    cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    return box[0] - pad <= cx <= box[2] + pad and box[1] - pad <= cy <= box[3] + pad


def _snap(page_text, y, direction):
    """裁切線不要切過文字：落在某行文字中間時，移到那行的上緣（往上）或下緣（往下）。"""
    for x0, y0, x1, y1, _ in page_text.words:
        if y0 < y < y1:
            y = y0 - 2 if direction < 0 else y1 + 2
    return y


def crop_rect(page_text, program, page_rect, boxes=(), hlines=()):
    """裁出配分表：優先用包含評分項目的表格框；沒有表格就以項目位置為中心往外留邊。找不到回傳 None。"""
    width, height = page_rect.width, page_rect.height
    item_rects = []
    for name, weight in program["items"]:
        item_rects += _find_rects(page_text, item_keys(name))
        item_rects += [w[:4] for w in page_text.words if re.search(rf"(?<!\d){weight}\s*%", unicodedata.normalize("NFKC", w[4]))]
    for weight in sub_weights(program):  # 插大書審細項比例（例如成績 40%、個人表現 60%）
        item_rects += [w[:4] for w in page_text.words if re.search(rf"(?<!\d){weight}\s*%", unicodedata.normalize("NFKC", w[4]))]
    keys, _ = dept_keys(program)
    dept_rects = _find_rects(page_text, keys)
    if not item_rects and not dept_rects:
        return None
    grade = transfer_grade(program)
    if grade and dept_rects:
        # 同頁有二年級、三年級兩列時，取同一列有「二」或「三」的那個系名
        grade_rows = [w for w in page_text.words if norm(w[4]) == grade]
        same_row = [r for r in dept_rects if any(abs((g[1] + g[3]) / 2 - (r[1] + r[3]) / 2) < 12 for g in grade_rows)]
        dept_rects = same_row or dept_rects
    anchor = dept_rects[0] if dept_rects else None
    shared_above = None
    if anchor and item_rects:
        below = sorted((r for r in item_rects if r[1] >= anchor[1] - 4), key=lambda r: r[1])
        if below:
            item_rects = [r for r in below if r[1] - below[0][1] < height * 0.4]
        else:
            # 評分項目寫在合併儲存格上方（同群組各系共用），取系名上方最近的那一個
            shared_above = max(item_rects, key=lambda r: r[1])
    if re.fullmatch(r"\d{6}", program["code"]):
        # 技優甄審簡章一頁兩個校系，各自一張表；用志願代碼找出這個校系的那張表
        code_rects = [w[:4] for w in page_text.words if w[4].strip() == program["code"]]
        own = [b for b in boxes if code_rects and _inside(code_rects[0], b)]
        if own:
            box = own[0]
            return (max(0, box[0] - 10), max(0, box[1] - 6),
                    min(width, box[2] + 10), min(height, _snap(page_text, box[3] + 22, 1)))
    targets = item_rects or dept_rects
    chosen = [b for b in boxes if any(_inside(r, b) for r in targets)]
    if anchor:
        with_dept = [b for b in chosen if _inside(anchor, b)]
        chosen = with_dept or [b for b in chosen if b[1] >= anchor[1] - 6] or chosen
    if chosen:
        left = min(b[0] for b in chosen)
        right = max(b[2] for b in chosen)
        top = min(b[1] for b in chosen)
        bottom = max(b[3] for b in chosen)
        if anchor and anchor[1] < top and top - anchor[1] < 160:
            top = anchor[1]  # 系名標題在表格上方
        if anchor and item_rects and not shared_above:
            # 表格被框線切成好幾塊時，配分可能落在下一塊：往下包到最後一個評分項目，系名上方太遠的部分不要
            bottom = max(bottom, max(r[3] for r in item_rects) + 10)
            if anchor[1] - top > height * 0.3:
                top = anchor[1] - 6
        if shared_above and bottom - top > height * 0.6:
            top = shared_above[1] - 6
            bottom = min(bottom, anchor[3] + 40)
        elif bottom - top > height * 0.6 and anchor and top < anchor[1] - 20:
            # 一張表列很多系：只截這個系那幾列
            # 沒有評分項目的插大校系（考科表）：系名常在儲存格中間，往上多留一段才看得到科目表頭
            top = anchor[1] - (6 if program["items"] else 60)
            if program["items"]:
                above = [y for y in hlines if top - 80 < y <= anchor[1] + 1]
                if above:
                    top = max(above) - 2  # 對齊這一列上方的框線
            ends = [r[3] for r in targets if r[3] > top]
            least = 140 if program["items"] else 230
            bottom = min(bottom, max(max(ends, default=top) + 30, top + least), top + height * 0.45)
        if bottom - top < 150:  # 表格太小（只有一兩格）：往下多截一段說明文字
            bottom = min(height, top + 220)
        if anchor and program["items"] and top >= anchor[1] - 20:
            above = [y for y in hlines if anchor[1] - 90 < y <= anchor[1] + 1]
            if above:
                top = max(above) + 8  # 對齊系名那一列上方的框線（下面會再往上留 10）
        return (max(0, left - 10), max(0, _snap(page_text, top - 10, -1)),
                min(width, right + 10), min(height, _snap(page_text, bottom + 10, 1)))
    rects = targets + ([anchor] if anchor else [])
    top = min(r[1] for r in rects) - 30
    bottom = max(r[3] for r in rects) + 50
    if not item_rects:
        bottom = top + height * 0.38
    xs = [w[0] for w in page_text.words] + [w[2] for w in page_text.words]
    left = max(0, min(xs) - 10) if xs else 0
    right = min(width, max(xs) + 10) if xs else width
    top = max(0, _snap(page_text, top, -1))
    bottom = min(height, _snap(page_text, bottom, 1))
    if bottom - top < 120:
        bottom = min(height, top + 160)
    return (left, top, right, bottom)


def render_webp(pdf_path, page_no, rect, out_path):
    import pymupdf
    from PIL import Image

    doc = pymupdf.open(pdf_path)
    page = doc[page_no - 1]
    clip = pymupdf.Rect(*rect) if rect else page.rect
    clip = clip & page.rect
    full_page = clip.is_empty or clip.width < 40 or clip.height < 40 or not rect
    if full_page:
        clip = page.rect
    pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=clip)
    image = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
    if image.width > MAX_WIDTH:
        image = image.resize((MAX_WIDTH, round(image.height * MAX_WIDTH / image.width)), Image.LANCZOS)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(out_path, "WEBP", quality=WEBP_QUALITY, method=6)
    return full_page


def render_clips(pdf_path, clips, out_path):
    """把一個或多個 (頁碼, (x0, y0, x1, y1)) 範圍裁下來，上下拼成一張（例如表頭在上一頁、或只取表頭＋本系那一列）。"""
    import pymupdf
    from PIL import Image

    doc = pymupdf.open(pdf_path)
    images = []
    for page_no, clip in clips:
        page = doc[page_no - 1]
        pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=pymupdf.Rect(*clip) & page.rect)
        images.append(Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB"))
    gap = 12 if len(images) > 1 else 0
    merged = Image.new("RGB", (max(i.width for i in images), sum(i.height for i in images) + gap * (len(images) - 1)), "white")
    y = 0
    for image in images:
        merged.paste(image, (0, y))
        y += image.height + gap
    if merged.width > MAX_WIDTH:
        merged = merged.resize((MAX_WIDTH, round(merged.height * MAX_WIDTH / merged.width)), Image.LANCZOS)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    merged.save(out_path, "WEBP", quality=WEBP_QUALITY, method=6)


# 2026-12-02 驗收：逐張看圖後，自動裁切範圍不對的校系改用人工指定範圍（座標單位是 PDF 點，頁碼是 PDF 實際頁序）
_CYUT_CLIPS = [(10, (54, 42, 544, 90)), (10, (54, 437, 544, 811))]
_CYUT_NOTE = "截表頭與資訊學院聯合招生整塊（各系組共用「歷年成績 40%＋個人表現資料 60%」）"
_UST_CLIPS = [(4, (24, 122, 571, 188)), (5, (24, 516, 571, 649))]
_UST_NOTE = "台聯大轉學考採筆試，沒有書審配分；截圖是第 1 頁表頭＋第 2 頁 A4 組 401～406 列，括號內是考科權重"
_USC_GROUP_NOTE = "同一張表各系共用右側附註，寫明「書面審查(100%)」"
MANUAL_CROPS = {
    "TRF-USC-ITM-2|115": {"clips": [(18, (30, 36, 566, 477))], "note": _USC_GROUP_NOTE + "；配分在同一頁，下一頁是考試時間表，不是跨頁"},
    "TRF-USC-ITM-3|115": {"clips": [(18, (30, 36, 566, 477))], "note": _USC_GROUP_NOTE + "；配分在同一頁，下一頁是考試時間表，不是跨頁"},
    "TRF-USC-SSM-2|115": {"clips": [(17, (30, 36, 566, 72)), (17, (30, 622, 566, 790))], "note": "截表頭＋國際企業、智慧服務管理兩個學程（共用附註「書面審查(100%)」）"},
    "TRF-USC-SSM-3|115": {"clips": [(17, (30, 36, 566, 72)), (17, (30, 622, 566, 790))], "note": "截表頭＋國際企業、智慧服務管理兩個學程（共用附註「書面審查(100%)」）"},
    "TRF-NTU-LIS-2|115": {"clips": [(24, (33, 49, 300, 770))], "note": "同頁左右兩系，只截左邊圖書資訊學系；筆試 100%"},
    "TRF-NTU-CSIE-2|115": {"clips": [(41, (299, 49, 568, 770))], "note": "同頁左右兩系，只截右邊資訊工程學系"},
    "TRF-NCHU-CSIE-2|115": {"clips": [(25, (54, 326, 548, 545))]},
    "TRF-CCU-CSIE-2|115": {"clips": [(25, (54, 544, 548, 762))]},
    "TRF-NCU-IM-2|115": {"clips": _UST_CLIPS, "note": _UST_NOTE},
    "TRF-NCCU-CS-2|115": {"clips": _UST_CLIPS, "note": _UST_NOTE},
    "TRF-NCCU-CS-3|115": {"clips": _UST_CLIPS, "note": _UST_NOTE},
    "TRF-NTHU-CS-2|115": {"clips": _UST_CLIPS, "note": _UST_NOTE},
    "TRF-CYUT-IM-W-2|115": {"clips": _CYUT_CLIPS, "note": _CYUT_NOTE},
    "TRF-CYUT-DM-W-2|115": {"clips": _CYUT_CLIPS, "note": _CYUT_NOTE},
    "TRF-CYUT-IE-W-2|115": {"clips": _CYUT_CLIPS, "note": _CYUT_NOTE},
    "TRF-CYUT-AI-W-2|115": {"clips": _CYUT_CLIPS, "note": _CYUT_NOTE},
    "TRF-CYUT-IC-W-2|115": {"clips": _CYUT_CLIPS, "note": _CYUT_NOTE},
    "TRF-NIU-CSIE-2|115": {"clips": [(13, (33, 40, 556, 170))]},
    "TRF-NIU-CSIE-W-2|115": {"clips": [(11, (49, 52, 569, 140)), (12, (49, 215, 569, 266))], "note": "表頭在上一頁，上下拼成一張"},
    "TRF-NIU-CSIE-3|115": {"clips": [(13, (33, 224, 556, 312)), (14, (33, 407, 556, 457))], "note": "表頭在上一頁，上下拼成一張"},
    "TRF-TKU-AI-W-2|115": {"clips": [(14, (36, 101, 560, 141)), (14, (36, 722, 560, 774))], "note": "截表頭＋本系那一列"},
    "TRF-TKU-CSIE-W-2|115": {"clips": [(16, (36, 55, 560, 180))]},
    "TRF-TKU-IM-W-2|115": {"clips": [(17, (36, 55, 560, 95)), (17, (36, 327, 560, 413))], "note": "截表頭＋本系那一列"},
    "TRF-NCYU-IM-W-2|115": {"clips": [(18, (53, 41, 563, 103.5)), (18, (53, 456, 563, 618))], "note": "截表頭＋本系那一列"},
    "TRF-NDHU-IM-W-2|115": {"clips": [(20, (40, 40, 556, 294))]},
    "TRF-THU-CSIE-W-2|115": {"clips": [(24, (54, 287, 541, 444))]},
    "TRF-NUTC-IM-N-2|115": {"clips": [(13, (90, 74, 548, 222)), (13, (90, 504, 548, 533))], "note": "截項目說明與表頭＋本系那一列（四技二年級欄）"},
    "TRF-NUTC-CSIE-N-2|115": {"clips": [(13, (90, 74, 548, 222)), (13, (90, 556, 548, 585))], "note": "截項目說明與表頭＋本系那一列（四技二年級欄）"},
    "NIGHT-TKM-BA|115": {"clips": [(12, (70, 108, 550, 304))]},
    "NIGHT-HDUT-CSIE|115": {"clips": [(9, (55, 715, 540, 784))]},
    # 12-02：宏國德霖 116 學年度二技進修部單招簡章（2026-11-26 公告）；計分公式在 PDF 第 9 頁（印第 6 頁）
    "NIGHT-HDUT-CSIE|116": {"clips": [(9, (55, 708, 540, 784))]},
    # 12-02：東吳 115 暑轉簡章；自動找頁會停在索引頁，指定分則頁（"page"）
    "TRF-SCU-IM-2|115": {"page": 26, "clips": [(26, (27, 136, 572, 276)), (26, (27, 578, 572, 626))],
                         "note": "資訊管理學系二年級考筆試「計算機概論×1」（簡章印第 17 頁），沒有書審配分"},
    "TRF-SCU-IM-3|115": {"page": 30, "clips": [(30, (45, 38, 552, 78)), (30, (45, 438, 552, 556))],
                         "note": "簡章寫「資料審查×1」，是唯一一項，等於系統的資料審查 100%（簡章印第 21 頁）"},
    "TRF-SCU-DS-2|115": {"page": 30, "clips": [(30, (45, 38, 552, 78)), (30, (45, 558, 552, 676))],
                         "note": "簡章寫「資料審查×1」，是唯一一項，等於系統的資料審查 100%（簡章印第 21 頁）"},
    "TRF-SCU-DS-3|115": {"page": 30, "clips": [(30, (45, 38, 552, 78)), (30, (45, 558, 552, 676))],
                         "note": "簡章寫「資料審查×1」，是唯一一項，等於系統的資料審查 100%（簡章印第 21 頁）"},
    "DAY-YT-IM|115": {"clips": [(9, (55, 384, 541, 672))]},
    "DAY-YT-BA|115": {"clips": [(9, (55, 384, 541, 672))]},
}
# 配分寫法和系統不同、要在畫面說明的校系（2026-12-02 資料代理報告第 4 節）
_MUST_NOTE = ("簡章寫「學業成績（總分 100 分）」「書面資料審查成績（總分 100 分）」，總成績＝兩項相加，"
              "等於各占一半，和系統的 50%／50% 相同")
EXTRA_NOTES = {
    "NIGHT-MUST-IM|115": _MUST_NOTE,
    "NIGHT-MUST-IEM|115": _MUST_NOTE,
    "NIGHT-MUST-BA|115": _MUST_NOTE,
    "DAY-NTUB-11507|115": ("北商總成績＝統測 25%＋書面資料審查 75%（見截圖紅框）；系統的「書面資料審查 100%」是書審內部比例，"
                           "簡章沒有再細分書審項目"),
}


# ---------------------------------------------------------------- 5. 主流程

def locate(program, pages, printed_map):
    hints = printed_page_hints(program["note"])
    best = None
    for page in pages:
        score, dept_hit, item_hits, weight_hits = score_page(page, program)
        printed = printed_map.get(page.page_no)
        if hints and printed in hints:
            score += 2 if len(hints) <= 2 else 1.5
        cand = (score, page, dept_hit, item_hits, weight_hits, printed)
        if best is None or score > best[0]:
            best = cand
    return best


def confidence_of(program, dept_hit, item_hits, weight_hits, weights_match, hint_ok):
    """high：系名、配分都對得上，評分項目名稱至少一半找得到；medium：配分對得上但缺系名或項目名稱不同；其餘 low。"""
    items = program["items"]
    if not items:
        return "medium" if dept_hit and hint_ok else "low"
    single_100 = len(items) == 1 and items[0][1] == 100 and not sub_weights(program)
    if dept_hit and weights_match and item_hits >= len(items) / 2 and not single_100:
        return "high"  # 只有一項 100% 又沒有細項比例時，「100%」到處都有，不算高信心
    if weights_match and (dept_hit or item_hits == len(items)):
        return "medium"
    if dept_hit and item_hits >= len(items) / 2 and weight_hits >= len(items) / 2:
        return "medium"
    return "low"


TECH_BONUS_KEY = "_technical_bonus|116"
KEEP_FIELDS = ("must_know", "year_status", "checked_at", "latest_note", "last_year_published", "link_url")
TECH_BONUS_URL = "https://www.jctv.ntut.edu.tw/downloads/116/enter/116enter_general.pdf"


def build_technical_bonus(pdf_dir, index):
    """116 技優甄審簡章「競賽、證照優待加分標準表」（印第 11～12 頁），兩頁裁切後上下拼成一張。"""
    import pymupdf
    from PIL import Image

    info = index.get(TECH_BONUS_URL)
    if not info or info.get("status") != "ok":
        return None
    doc = pymupdf.open(pdf_dir / info["file"])
    start_page = next((p for p in doc if "優待加分標準如下表" in unicodedata.normalize("NFKC", p.get_text())
                       and "採計之競賽類別" in unicodedata.normalize("NFKC", p.get_text())), None)
    if start_page is None:
        return None
    end_page = doc[start_page.number + 1]
    top = start_page.search_for("二技技優甄審入學採計之競賽類別")
    bottom = end_page.search_for("二技技優甄審入學認可之各項競賽")
    clips = [(start_page, pymupdf.Rect(30, (top[0].y0 - 8) if top else 0, start_page.rect.width - 30,
                                       start_page.rect.height - 40)),
             (end_page, pymupdf.Rect(30, 40, end_page.rect.width - 30,
                                     (bottom[0].y0 - 4) if bottom else end_page.rect.height - 40))]
    images = []
    for page, clip in clips:
        pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=clip)
        images.append(Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB"))
    width = max(i.width for i in images)
    merged = Image.new("RGB", (width, sum(i.height for i in images) + 16), "white")
    y = 0
    for image in images:
        merged.paste(image, (0, y))
        y += image.height + 16
    if merged.width > MAX_WIDTH:
        merged = merged.resize((MAX_WIDTH, round(merged.height * MAX_WIDTH / merged.width)), Image.LANCZOS)
    out = IMAGE_DIR / "technical_bonus_116.webp"
    out.parent.mkdir(parents=True, exist_ok=True)
    merged.save(out, "WEBP", quality=WEBP_QUALITY, method=6)
    text = unicodedata.normalize("NFKC", start_page.get_text() + end_page.get_text())
    found = all(k in text for k in ("乙級技術士證", "15%、8%或4%", "甲級技術士證"))
    printed = start_page.get_text().split("\n", 1)[0].strip().split()[-1]
    return {"school": "技專校院招生委員會聯合會", "department": "技優保送及甄審 優待加分標準",
            "pdf_url": TECH_BONUS_URL, "page": start_page.number + 1,
            "printed_page": f"第{printed}頁" if printed.isdigit() else "",
            "image": "img/prospectus/technical_bonus_116.webp",
            "confidence": "high" if found else "medium", "weights_match": None,
            "note": f"116 學年度技優甄審：競賽、證照優待加分標準（第 11～12 頁）；截圖把實際第 {start_page.number + 1}、"
                    f"{start_page.number + 2} 頁的表格上下拼成一張"}


def fill_entry(entry, key, program, pdf_path, page_cache, cache_dir, image_dir):
    """在一本簡章裡找出這個校系的配分頁、裁成截圖，把頁碼與核對結果填進 entry。"""
    import pymupdf

    if pdf_path not in page_cache:
        doc = pymupdf.open(pdf_path)
        loaded = load_pages(pdf_path, cache_dir)
        page_rects = [p.rect for p in doc]
        page_cache[pdf_path] = (loaded, page_rects, printed_page_map(loaded, [r.height for r in page_rects]))
    pages, rects, printed_map = page_cache[pdf_path]
    score, page, dept_hit, item_hits, weight_hits, printed = locate(program, pages, printed_map)
    forced = (MANUAL_CROPS.get(key) or {}).get("page")
    if forced:  # 人工指定頁（自動找頁停在索引頁之類的情況）
        page = next(p for p in pages if p.page_no == forced)
        _, dept_hit, item_hits, weight_hits = score_page(page, program)
        printed = printed_map.get(page.page_no)
    hints = printed_page_hints(program["note"])
    hint_ok = (printed in hints) if (hints and printed) else bool(not hints)
    _, weights_match = weights_on_page(program, page.text)
    entry.update(page=page.page_no, printed_page=f"第{printed}頁" if printed else "",
                 weights_match=weights_match,
                 confidence=confidence_of(program, dept_hit, item_hits, weight_hits, weights_match, hint_ok))
    notes = []
    if page.ocr:
        notes.append("掃描頁，用本機 OCR 找位置")
    if hints and printed and printed not in hints:
        notes.append(f"種子出處寫第{'、'.join(map(str, hints))}頁，找到的頁面印第{printed}頁")
    if program["items"] and not weights_match:
        missing = [f"{n} {w}%" for n, w in program["items"] if not weight_found(page.text, w)]                     or [f"{n} {w}%（細項 {'、'.join(map(str, sub_weights(program)))}%）" for n, w in program["items"]]
        notes.append("頁面上找不到配分：" + "；".join(missing))
    pdf_page = pymupdf.open(pdf_path)[page.page_no - 1]
    filename = f"{re.sub(r'[^0-9A-Za-z_-]', '_', program['code'])}_{program['year']}.webp"
    manual = MANUAL_CROPS.get(key)
    if manual:
        # 人工指定裁切範圍（自動裁切判斷錯的校系；2026-12-02 驗收逐張看圖後補）
        clip_pages = {pg for pg, _ in manual["clips"]}
        assert page.page_no in clip_pages, f"{key} 手動裁切沒有包含找到的第 {page.page_no} 頁"
        render_clips(pdf_path, manual["clips"], image_dir / filename)
        rect = None
        inside = []
        doc_m = pymupdf.open(pdf_path)
        for pg, clip in manual["clips"]:
            inside += [unicodedata.normalize("NFKC", w[4])
                       for w in doc_m[pg - 1].get_text("words", clip=pymupdf.Rect(*clip))]
    else:
        rect = crop_rect(page, program, rects[page.page_no - 1], table_boxes(pdf_page), horizontal_lines(pdf_page))
        if render_webp(pdf_path, page.page_no, rect, image_dir / filename):
            notes.append("找不到配分表位置，存整頁")
        inside = [unicodedata.normalize("NFKC", w[4]) for w in page.words if _inside(w[:4], rect, pad=0)] if rect else []
    if not dept_hit:
        notes.append("頁面上沒有系名（可能是全校共用的計分方式，請對照）")
    weights = [w for _, w in program["items"]] + sub_weights(program)
    if (rect or manual) and weights:
        if not any(weight_found(t, w, strict=True) for t in inside for w in weights):
            if key not in EXTRA_NOTES:
                notes.append("截圖範圍內看不到配分數字，請開原頁核對")
            if entry["confidence"] == "high":
                entry["confidence"] = "medium"
    if manual and manual.get("note"):
        notes.append(manual["note"])
    if key in EXTRA_NOTES:
        notes.append(EXTRA_NOTES[key])
    entry["image"] = f"img/prospectus/{filename}"
    entry["note"] = "；".join(notes)


def run_job(job_path):
    """網站「一鍵更新」用：做一本簡章裡的幾個校系，結果寫在同一個資料夾的 job.out.json。
    工作內容由 app/services/prospectus_pages.py 準備；這裡不上網，也不改 app/ 底下的檔案。"""
    import pymupdf

    job = json.loads(Path(job_path).read_text(encoding="utf-8"))
    pdf_path, page_cache, result = Path(job["pdf"]), {}, {}
    texts = [page.get_text() for page in pymupdf.open(pdf_path)]
    for row in job["programs"]:
        key = f"{row['code']}|{row['year']}"
        program = {**row, "items": [tuple(item) for item in row["items"]]}
        entry = {"school": row["school"], "department": row["department"], "page": None, "printed_page": "",
                 "image": None, "confidence": "low", "weights_match": None, "note": ""}
        try:
            fill_entry(entry, key, program, pdf_path, page_cache, Path(job["cache"]), Path(job["images"]))
        except Exception as exc:  # noqa: BLE001 - 一個校系做不出來，不影響同一本的其他校系
            entry.update(image=None, confidence="low", note=f"做不出來：{type(exc).__name__}")
        if entry["page"] and re.fullmatch(r"\d{6}", row["code"]):
            found = re.search(rf"志願代碼\s*{row['code']}(?:(?!志願代碼).)*?招生名額\s*(\d+)", texts[entry["page"] - 1], re.S)
            entry["quota"] = int(found.group(1)) if found else None
        result[key] = entry
    Path(job_path).with_suffix(".out.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")


def build(only=None, skip_download=False, pdf_dir=None, refresh=False):
    import pymupdf

    pdf_dir = Path(pdf_dir) if pdf_dir else default_pdf_dir()
    cache_dir = pdf_dir / "_text_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    programs = load_programs()
    urls = list(OrderedDict.fromkeys(p["url"] for p in programs.values() if p["url"]))
    if only:
        urls = list(OrderedDict.fromkeys(programs[k]["url"] for k in programs
                                         if programs[k]["code"] in only and programs[k]["url"]))
    index = load_index(pdf_dir) if skip_download else download_all(urls, pdf_dir, refresh=refresh)

    result = json.loads(OUTPUT_JSON.read_text(encoding="utf-8")) if OUTPUT_JSON.exists() else {}
    page_cache = {}
    for key, program in programs.items():
        if only and program["code"] not in only:
            continue
        entry = {"school": program["school"], "department": program["department"],
                 "pdf_url": program["url"] or None, "page": None, "printed_page": "",
                 "image": None, "confidence": "low", "weights_match": None, "note": ""}
        info = index.get(program["url"]) if program["url"] else None
        if not program["url"]:
            entry["note"] = "種子資料沒有簡章網址"
        elif not info or info.get("status") != "ok":
            reason = (info or {}).get("reason") or "簡章沒有下載"
            entry["note"] = reason if "PDF" in reason else f"簡章無法下載（{reason.split(':')[0]}），只附網址"
        else:
            fill_entry(entry, key, program, pdf_dir / info["file"], page_cache, cache_dir, IMAGE_DIR)
        # 12-02：學年度查證（year_status 等）和人工補的截圖、連結由人工維護，重做截圖時保留
        for keep in KEEP_FIELDS:
            if keep in result.get(key, {}):
                entry[keep] = result[key][keep]
        result[key] = entry
        print(key, entry["page"], entry["confidence"], entry["note"][:60], flush=True)

    if not only or "technical_bonus" in only:
        bonus = build_technical_bonus(pdf_dir, index)
        if bonus:
            result[TECH_BONUS_KEY] = bonus
    ordered = OrderedDict((k, result[k]) for k in programs if k in result)
    if TECH_BONUS_KEY in result:
        ordered[TECH_BONUS_KEY] = result[TECH_BONUS_KEY]
    OUTPUT_JSON.write_text(json.dumps(ordered, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    total = sum(p.stat().st_size for p in IMAGE_DIR.glob("*.webp"))
    print(f"完成：{len(ordered)} 筆，截圖共 {total / 1024 / 1024:.2f} MB")
    return ordered


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", nargs="*", help="只重做這些志願代碼")
    parser.add_argument("--skip-download", action="store_true", help="不連網，只用已下載的 PDF")
    parser.add_argument("--refresh", action="store_true", help="重新下載已下載過的 PDF")
    parser.add_argument("--pdf-dir", help="PDF 存放資料夾")
    parser.add_argument("--download-only", action="store_true", help="只下載 PDF")
    parser.add_argument("--job", help="網站一鍵更新用：工作內容的 JSON 檔")
    args = parser.parse_args(argv)
    if args.job:
        return run_job(args.job)
    if args.download_only:
        programs = load_programs()
        urls = list(OrderedDict.fromkeys(p["url"] for p in programs.values() if p["url"]))
        download_all(urls, Path(args.pdf_dir) if args.pdf_dir else default_pdf_dir(), refresh=args.refresh)
        return
    build(only=set(args.only) if args.only else None, skip_download=args.skip_download,
          pdf_dir=args.pdf_dir, refresh=args.refresh)


if __name__ == "__main__":
    main()
