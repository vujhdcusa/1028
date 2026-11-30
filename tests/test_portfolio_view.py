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
    assert [row["no"] for row in data["toc"]] == [f"{n:02d}" for n in range(1, len(data["toc"]) + 1)]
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
        identity_table = next(table for table in word.tables
                              if table.cell(0, 0).text == "學生姓名")
        fields = {row.cells[0].text: row.cells[1].text for row in identity_table.rows}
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
    from app.models import CredentialRecord, Portfolio, PortfolioEvidence, SourceDocument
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
        db.session.flush()
        credential = CredentialRecord(student_id=student.id, source_document_id=document.id,
                                      credential_name="測試證照", confirmation_status="confirmed")
        db.session.add(credential)
        db.session.commit()
        source_id = document.id
        credential_id = credential.id
        evidence_id = evidence.id
        foreign_id = autobiography_images.save_image(student.id + 10000, BytesIO(picture_bytes))

    editor = client.get(f"/student/autobiography?program_id={program_id}").get_data(as_text=True)
    assert f'data-choose-credential-file="{credential_id}"' in editor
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
        f"paper_note_credential_{credential_id}": "1",
        f"paper_note_credential_{credential_id}_image": [imported["id"], foreign_id],
        "paper_material_07": ["image:" + contest["id"], "image:" + uploaded["id"]],
    })
    assert response.status_code == 302
    preview = client.get(f"/student/portfolio-view/{program_id}").get_data(as_text=True)
    for chapter, image in (("06", imported), ("07", contest), ("07", uploaded)):
        section = preview.split(f'id="chapter-{chapter}"', 1)[1].split('</section>', 1)[0]
        assert f'src="{image["url"]}"' in section
    assert foreign_id not in preview
    with app.app_context():
        student = User.query.filter_by(username="stu").one()
        target = db.session.get(AdmissionProgram, program_id)
        assert latest_draft(student, target).content_json["paper_credential_images"] == {
            str(credential_id): [imported["id"]],
        }
        word = Document(build_package_docx(student, target))
        chapter = None
        images = {"證照證明": 0, "競賽成果": 0}
        for paragraph in word.paragraphs:
            if paragraph.style.name == "Heading 1":
                chapter = paragraph.text[3:].removesuffix("（選放）")
            if chapter in images:
                images[chapter] += len(paragraph._p.xpath(".//w:drawing"))
        assert images == {"證照證明": 2, "競賽成果": 2}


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
        word_images = {}
        credential_name = None
        for paragraph in word.paragraphs:
            if paragraph.style.name in ("Heading 1", "Heading 2"):
                credential_name = None
            elif paragraph.style.name == "Heading 3":
                credential_name = paragraph.text
                word_images[credential_name] = 0
            if credential_name:
                word_images[credential_name] += len(paragraph._p.xpath(".//w:drawing"))
        assert word_images["測試圖片證照"] == word_images["測試網頁圖證照"] == 1
        assert word_images["測試PDF證照"] == 0
        assert "測試未確認證照" not in word_images

    for url in (f"/student/autobiography?program_id={program_id}", f"/student/portfolio-view/{program_id}"):
        html = client.get(url).get_data(as_text=True)
        chapter = html.split('id="chapter-06"', 1)[1].split('data-chapter-materials', 1)[0]
        assert f'src="/student/learning-profile/documents/{image_id}/view"' in chapter
        assert f'src="/student/learning-profile/documents/{webp_id}/view"' in chapter
        assert "測試圖片證照" in chapter and "pv-credential-photos" in chapter
        assert f"/documents/{pdf_id}/view" not in chapter and f"/documents/{draft_id}/view" not in chapter
