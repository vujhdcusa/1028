"""備審 A4 頁面資料：目錄依加權、求學歷程取最高分課程與同年度成果、只用已確認資料。（僅為測試資料）"""
from app.models import AdmissionProgram, User
from app.services import portfolio_view
from tests.test_autobiography import ANSWERS, app, choose_target, login, program  # noqa: F401


def _data(app):
    client = login(app)
    choose_target(app, client)
    client.post("/student/autobiography/generate", data={"program_id": program(app), **ANSWERS})
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        prog = AdmissionProgram.query.filter_by(program_code="208003").one()
        return portfolio_view.build(student, prog), prog.school_name


def test_cover_toc_and_pages_follow_program(app):
    data, school = _data(app)
    assert data["cover"]["school"] == school and data["cover"]["applicant"]
    pages = [row["page"] for row in data["toc"]]
    assert pages == sorted(pages) and pages[0] == 3  # 1 封面、2 目錄，章節從第 3 頁起
    numbers = [row["no"] for row in data["toc"] if row["no"]]      # 12-17：第幾項-第幾章
    assert numbers[0] == "1-1" and len(numbers) == len(set(numbers))
    assert data["has_draft"] and data["bio"] and any("未來" in p["title"] for p in data["plan"])


def test_resume_lists_confirmed_items_only_and_years_pick_top_courses(app):
    data, _ = _data(app)
    assert data["resume"]["name"] and isinstance(data["resume"]["credentials"], list)
    for year in data["years"]:
        scores = [c["score"] for c in year["courses"]]
        assert scores == sorted(scores, reverse=True) and len(scores) <= portfolio_view.TOP_COURSES


def test_route_requires_own_target_and_renders(app):
    client = login(app)
    choose_target(app, client)
    response = client.get(f"/student/portfolio-view/{program(app)}")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'id="chapter-resume"' in html
    assert "學生姓名" in html
    assert "求學歷程" in html


def test_autobiography_renders_shared_a4_without_iframe(app):
    client = login(app)
    choose_target(app, client)
    program_id = program(app)
    client.post("/student/autobiography/manual", data={
        "program_id": program_id, "proud": "整理展示用資料",
    })
    response = client.get(f"/student/autobiography?program_id={program_id}")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'class="bio-paper-workspace f5"' in html   # 融合 5 版面
    assert 'id="chapter-resume"' in html
    assert 'data-inline-paragraph=' in html
    assert 'id="bio-a4-frame"' not in html


def test_paper_material_can_be_reused_and_removed_per_chapter(app):
    from docx import Document
    from app.services.autobiography_service import build_facts, latest_draft
    from app.services.package_service import build_package_docx

    client = login(app)
    choose_target(app, client)
    program_id = program(app)
    client.post("/student/autobiography/manual", data={"program_id": program_id, "proud": "測試第一段"})
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        target = AdmissionProgram.query.filter_by(program_code="208003").one()
        fact = next(item for item in build_facts(student, target)["items"] if "校園黑客松" in item["text"])
        draft_id = latest_draft(student, target).id
    key = fact["evidence_id"]
    response = client.post(f"/student/autobiography/{draft_id}/save", data={
        "paragraph_0": "測試第一段", "paper_materials_present": "1",
        "paper_name": "僅為測試資料", "paper_class_name": "測試班級",
        "paper_material_resume": key, "paper_material_03": [key, key], "paper_material_10": key,
    })
    assert response.status_code == 302
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        target = AdmissionProgram.query.filter_by(program_code="208003").one()
        draft = latest_draft(student, target)
        assert draft.content_json["paper_materials"]["03"] == [key]
        assert draft.content_json["paper_materials"]["10"] == [key]
        word = Document(build_package_docx(student, target))
        assert sum(p.text == fact["text"] for p in word.paragraphs) == 3
        resume = portfolio_view.build(student, target)["resume"]
        # 11-30 組員改版封面後，簡歷表變成 Word 第一個表格；用「學生姓名」找，不寫死位置
        resume_table = next(t for t in word.tables if t.cell(0, 0).text == "學生姓名")
        fields = {row.cells[0].text: row.cells[1].text for row in resume_table.rows}
        assert fields == {"學生姓名": resume["name"], "就讀班級": resume["class_name"]}
        assert fields == {"學生姓名": "僅為測試資料", "就讀班級": "測試班級"}
        draft_id = draft.id
    response = client.post(f"/student/autobiography/{draft_id}/save", data={
        "paragraph_0": "測試第一段", "paper_materials_present": "1", "paper_material_10": key,
    })
    assert response.status_code == 302
    html = client.get(f"/student/portfolio-view/{program_id}").get_data(as_text=True)
    assert 'data-chapter-materials="03"' not in html
    assert 'data-chapter-materials="10"' in html


def test_certificate_and_contest_images_in_a4_and_word(app, tmp_path):
    from io import BytesIO

    from docx import Document
    from PIL import Image
    from werkzeug.datastructures import FileStorage

    from app.extensions import db
    from app.models import Portfolio, PortfolioEvidence, SourceDocument
    from app.services import autobiography_images
    from app.services.autobiography_service import latest_draft
    from app.services.package_service import build_package_docx

    client = login(app)
    choose_target(app, client)
    program_id = program(app)
    client.post("/student/autobiography/manual", data={"program_id": program_id, "proud": "測試第一段"})
    source = tmp_path / "demo.png"
    source_pdf = tmp_path / "demo.pdf"
    with Image.new("RGB", (40, 60), color="blue") as picture:
        picture.save(source)
        picture.save(source_pdf)
    picture_bytes = source.read_bytes()
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        target = db.session.get(AdmissionProgram, program_id)
        draft_id = latest_draft(student, target).id
        document = SourceDocument(owner_id=student.id, display_name="測試證照.png",
                                  document_type="credential", file_path=str(source), sha256="0" * 64)
        competition = Portfolio.query.filter_by(student_id=student.id, category="competition").first()
        evidence = PortfolioEvidence(portfolio_id=competition.id, evidence_type="file",
                                     display_name="測試獎狀.pdf", file_path=str(source_pdf))
        db.session.add_all([document, evidence])
        db.session.commit()
        source_id = document.id
        evidence_id = evidence.id
        foreign_id = autobiography_images.save_image(student.id + 10000, BytesIO(picture_bytes))

    editor = client.get(f"/student/autobiography?program_id={program_id}").get_data(as_text=True)
    # 11-30 組員改版：證照章（06）改成每張證照各自「插入照片／從我的檔案選擇」，整章上傳只留在競賽章（07）
    assert 'data-chapter-image-upload="07"' in editor
    assert f'data-import-chapter-image="/student/internship-resume/import/{source_id}"' in editor
    assert f'data-import-chapter-image="/student/autobiography/import-evidence/{evidence_id}"' in editor
    assert f'<img src="/student/learning-profile/documents/{source_id}/view"' in editor
    assert f'<img src="/student/evidence/{evidence_id}/view"' not in editor
    assert 'class="bio-source-file__fallback">PDF</span>' in editor
    assert client.get(f"/student/learning-profile/documents/{source_id}/view").data == picture_bytes
    imported = client.post(f"/student/internship-resume/import/{source_id}").get_json()
    contest = client.post(f"/student/autobiography/import-evidence/{evidence_id}").get_json()
    uploaded = client.post("/student/autobiography/images", data={
        "image": FileStorage(BytesIO(picture_bytes), filename="contest.png", content_type="image/png"),
    }).get_json()
    response = client.post(f"/student/autobiography/{draft_id}/save", data={
        "paragraph_0": "測試第一段", "paper_materials_present": "1",
        "paper_material_06": ["image:" + imported["id"], "image:" + foreign_id],
        "paper_material_07": ["image:" + contest["id"], "image:" + uploaded["id"]],
    })
    assert response.status_code == 302
    preview = client.get(f"/student/portfolio-view/{program_id}").get_data(as_text=True)
    for chapter, image in (("07", contest), ("07", uploaded)):
        section = preview.split(f'id="chapter-{chapter}"', 1)[1].split('</section>', 1)[0]
        assert f'src="{image["url"]}"' in section
    # 11-30 組員改版：證照章（06）的照片改掛在每張證照底下，新的整章圖片不再收（前端選 06 時會改問要放哪張證照）
    credential_chapter = preview.split('id="chapter-06"', 1)[1].split('</section>', 1)[0]
    assert f'src="{imported["url"]}"' not in credential_chapter
    assert foreign_id not in preview
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        target = db.session.get(AdmissionProgram, program_id)
        word = Document(build_package_docx(student, target))
        # 封面另外有正式標誌，只計算有「補充素材」標題的內文圖片。
        in_materials = False
        images = 0
        for paragraph in word.paragraphs:
            if paragraph.style.name in ("Heading 1", "Heading 2"):
                in_materials = paragraph.text == "補充素材"
            if in_materials:
                images += len(paragraph._p.xpath(".//w:drawing"))
        assert images == 2  # 只剩競賽章兩張；證照章新圖片改掛在各張證照下


def test_confirmed_credential_images_fill_certificate_chapter_like_word(app, tmp_path):
    """證照證明章自動放「已確認、上傳的是圖片」的證照，跟 Word 匯出同一套規則；未確認或 PDF 不放。（僅為測試資料）"""
    from datetime import date

    from docx import Document
    from PIL import Image

    from app.extensions import db
    from app.models import CredentialRecord, SourceDocument
    from app.services.package_service import build_package_docx

    client = login(app)
    choose_target(app, client)
    program_id = program(app)
    client.post("/student/autobiography/manual", data={"program_id": program_id, "proud": "測試第一段"})
    picture = tmp_path / "cert.png"
    webp = tmp_path / "cert-webp.png"
    with Image.new("RGB", (40, 60), color="green") as image:
        image.save(picture)
        image.save(webp, format="WEBP")
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        documents = [SourceDocument(owner_id=student.id, display_name=name, document_type="credential",
                                    file_path=str(path), sha256="0" * 64)
                     for name, path in (("測試證照圖.png", picture), ("測試證照網頁圖.png", webp),
                                        ("測試證照.pdf", picture), ("未確認證照.png", picture))]
        db.session.add_all(documents)
        db.session.flush()
        for document, name, status in zip(documents, ("測試圖片證照", "測試網頁圖證照", "測試PDF證照", "測試未確認證照"),
                                          ("confirmed", "confirmed", "confirmed", "draft")):
            db.session.add(CredentialRecord(student_id=student.id, source_document_id=document.id,
                                            credential_name=name, issue_date=date(2025, 3, 1),
                                            confirmation_status=status))
        db.session.commit()
        image_id, webp_id, pdf_id, draft_id = (d.id for d in documents)
        target = db.session.get(AdmissionProgram, program_id)
        word = Document(build_package_docx(student, target))
        # 11-30 組員改版：Word 證照清單改成「證照名稱標題＋資訊＋照片段落」，不再放在表格裡
        paragraphs = word.paragraphs
        start = next(i for i, p in enumerate(paragraphs) if p.text == "證照清單")
        end = next((i for i, p in enumerate(paragraphs[start + 1:], start + 1)
                    if p.style.name.startswith("Heading") and p.style.name < "Heading 3"), len(paragraphs))
        section = paragraphs[start:end]
        assert any(p.text == "測試圖片證照" for p in section)
        word_images = sum(len(p._p.xpath(".//w:drawing")) for p in section)

    for url in (f"/student/autobiography?program_id={program_id}", f"/student/portfolio-view/{program_id}"):
        html = client.get(url).get_data(as_text=True)
        chapter = html.split('id="chapter-06"', 1)[1].split('data-chapter-materials', 1)[0]
        assert f'src="/student/learning-profile/documents/{image_id}/view"' in chapter
        assert f'src="/student/learning-profile/documents/{webp_id}/view"' in chapter
        assert "測試圖片證照" in chapter
        assert f"/documents/{pdf_id}/view" not in chapter and f"/documents/{draft_id}/view" not in chapter
    assert word_images == 2


def test_transcript_scan_follows_confirmed_courses_into_a4_and_word(app, tmp_path):
    """12-03 使用者：成績單上傳了，掃描圖要跟到備審第 03 章（畫面與 Word）。只放「已確認課程」的來源檔，轉過方向照轉。（僅為測試資料）"""
    from docx import Document
    from PIL import Image

    from app.extensions import db
    from app.models import LearningCourseRecord, SourceDocument
    from app.services import autobiography_images
    from app.services.package_service import build_package_docx, transcript_scans

    client = login(app)
    choose_target(app, client)
    program_id = program(app)
    client.post("/student/autobiography/manual", data={"program_id": program_id, "proud": "測試第一段"})
    picture = tmp_path / "transcript.png"
    with Image.new("RGB", (80, 40), color="white") as image:
        image.save(picture)
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        confirmed = SourceDocument(owner_id=student.id, display_name="測試成績單.png", document_type="transcript",
                                   file_path=str(picture), sha256="1" * 64, page_rotation=90)
        waiting = SourceDocument(owner_id=student.id, display_name="還沒確認的成績單.png", document_type="transcript",
                                 file_path=str(picture), sha256="2" * 64)
        db.session.add_all([confirmed, waiting])
        db.session.flush()
        for source, status, name in ((confirmed, "confirmed", "測試課程甲"), (confirmed, "confirmed", "測試課程乙"),
                                     (waiting, "draft", "測試課程丙")):
            db.session.add(LearningCourseRecord(student_id=student.id, source_document_id=source.id, course_name=name,
                                                normalized_course_name=name, school_year=113, semester="1", credits=2, score=90,
                                                confirmation_status=status))
        db.session.commit()
        target = db.session.get(AdmissionProgram, program_id)
        scans = transcript_scans(student, target)
        assert [scan["name"] for scan in scans] == ["測試成績單.png"]  # 同一份只放一次；沒確認的不放
        assert transcript_scans(student, target) == scans           # 重開頁面不會多出新檔
        with Image.open(autobiography_images.image_path(student.id, scans[0]["image_id"])) as saved:
            assert saved.height > saved.width                        # 橫的 80×40，學生選向右轉 90 度後變直的
        word = Document(build_package_docx(student, target))
        index = next(i for i, p in enumerate(word.paragraphs) if p.text == "成績單掃描檔：測試成績單.png")
        assert word.paragraphs[index + 1]._p.xpath(".//w:drawing")
        image_id = scans[0]["image_id"]
    html = client.get(f"/student/portfolio-view/{program_id}").get_data(as_text=True)
    assert "data-transcript-scans" in html and image_id in html and "還沒確認的成績單" not in html
