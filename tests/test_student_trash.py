"""資源回收桶（12-14）：清單、還原、只看得到自己的、送審後不能還原佐證。僅為測試資料。"""
from datetime import datetime, timedelta, timezone

from app import db
from app.models import Notification, Portfolio, PortfolioEvidence, SystemSetting
from app.services import review_snapshot_service, storage_service, trash_service
from tests.test_retention_audit import add_record, app, evidence_id_of, login, logs_of, upload_evidence, user_id  # noqa: F401


def _restore(client, *keys):
    return client.post("/student/trash", data={"item": list(keys)}, follow_redirects=True).get_data(as_text=True)


def test_deleted_record_is_listed_and_comes_back_with_its_evidence(app):  # noqa: F811
    record_id = add_record(app, title="刪錯的活動", status="draft")
    client = login(app)
    upload_evidence(client, record_id)
    evidence_id = evidence_id_of(app, record_id)
    page = client.post(f"/student/portfolio/{record_id}/delete", follow_redirects=True).get_data(as_text=True)
    assert "/student/trash" in page
    with app.app_context():
        location = db.session.get(PortfolioEvidence, evidence_id).file_path
        assert storage_service.is_marked_deleted(location)

    page = client.get("/student/trash").get_data(as_text=True)
    assert "刪錯的活動" in page and "連同 1 個佐證一起還原" in page
    assert "已還原 1 筆" in _restore(client, f"record:{record_id}")

    with app.app_context():
        assert len(db.session.get(Portfolio, record_id).evidence_items) == 1
        assert not storage_service.is_marked_deleted(location)
    assert "刪錯的活動" in client.get("/student/portfolio").get_data(as_text=True)
    assert "回收桶是空的" in client.get("/student/trash").get_data(as_text=True)
    assert logs_of(app, "portfolio.restore")


def test_evidence_deleted_earlier_stays_in_the_bin(app):  # noqa: F811
    record_id = add_record(app, title="活動甲", status="draft")
    client = login(app)
    upload_evidence(client, record_id)
    evidence_id = evidence_id_of(app, record_id)
    client.post(f"/student/evidence/{evidence_id}/delete")
    with app.app_context():
        db.session.get(PortfolioEvidence, evidence_id).deleted_at = datetime.now(timezone.utc) - timedelta(days=1)
        db.session.commit()
    client.post(f"/student/portfolio/{record_id}/delete")
    page = _restore(client, f"record:{record_id}")
    assert "photo.png" in page
    _restore(client, f"evidence:{evidence_id}")
    assert client.get(f"/student/evidence/{evidence_id}/view").status_code == 200


def test_other_students_items_are_invisible_and_cannot_be_restored(app):  # noqa: F811
    record_id = add_record(app, title="別人的活動")
    with app.app_context():
        record = db.session.get(Portfolio, record_id)
        record.student_id = user_id(app, "teacher")
        record.deleted_at = datetime.now(timezone.utc)
        db.session.commit()
    client = login(app)
    assert "別人的活動" not in client.get("/student/trash").get_data(as_text=True)
    assert "沒有還原任何資料" in _restore(client, f"record:{record_id}", "record:abc", "x")
    with app.app_context():
        assert db.session.get(Portfolio, record_id).deleted_at is not None
    assert login(app, "teacher").get("/student/trash").status_code in (302, 403)


def test_evidence_of_submitted_record_is_not_restored(app, monkeypatch):  # noqa: F811
    record_id = add_record(app, status="draft")
    client = login(app)
    upload_evidence(client, record_id)
    evidence_id = evidence_id_of(app, record_id)
    client.post(f"/student/evidence/{evidence_id}/delete")
    monkeypatch.setattr(trash_service.review_snapshot_service, "is_submitted", lambda item: True)
    assert "已經送審" in _restore(client, f"evidence:{evidence_id}")
    with app.app_context():
        assert db.session.get(PortfolioEvidence, evidence_id).deleted_at is not None


def _bin(app, client, title="要丟的活動"):  # noqa: F811
    record_id = add_record(app, title=title, status="draft")
    upload_evidence(client, record_id)
    with app.app_context():
        location = PortfolioEvidence.query.filter_by(portfolio_id=record_id).one().file_path
    client.post(f"/student/portfolio/{record_id}/delete")
    return record_id, location


def _file_exists(app, location):  # noqa: F811
    with app.app_context():
        return storage_service.backend_for(location).path(location).is_file()


def test_student_can_delete_permanently_with_file(app):  # noqa: F811
    client = login(app)
    record_id, location = _bin(app, client)
    assert _file_exists(app, location)
    page = client.get("/student/trash").get_data(as_text=True)
    assert "30 天" in page and "永久刪除" in page and "不能復原" in page
    page = client.post("/student/trash", data={"action": "purge", "item": f"record:{record_id}"},
                       follow_redirects=True).get_data(as_text=True)
    assert "已永久刪除 1 筆" in page and not _file_exists(app, location)
    with app.app_context():
        assert db.session.get(Portfolio, record_id) is None and PortfolioEvidence.query.count() == 0
    assert logs_of(app, "portfolio.purge")[0]["detail"] == {"by": "student"}


def test_expired_items_are_purged_and_student_is_warned_first(app):  # noqa: F811
    client = login(app)
    record_id, location = _bin(app, client)
    kept_id = add_record(app, title="還在用的活動")
    long_ago = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=400)
    with app.app_context():
        record = db.session.get(Portfolio, record_id)
        record.deleted_at = long_ago
        db.session.commit()
        assert trash_service.run_daily() == 0  # 上線前就刪的舊資料，從上線那天開始算
        row = SystemSetting.query.filter_by(key=trash_service.SINCE_KEY).one()
        row.value = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=25)).isoformat()
        db.session.commit()
        assert trash_service.run_daily() == 0 and trash_service.run_daily() == 0
        assert Notification.query.filter(Notification.notify_key.like("trash:%")).count() == 1
        row.value = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=31)).isoformat()
        db.session.commit()
        assert trash_service.run_daily() == 1
        assert db.session.get(Portfolio, record_id) is None and db.session.get(Portfolio, kept_id) is not None
    assert not _file_exists(app, location)
    assert logs_of(app, "portfolio.purge")[0]["detail"] == {"by": "expired"}


def test_shared_file_and_formal_records_are_kept(app, monkeypatch):  # noqa: F811
    client = login(app)
    record_id, location = _bin(app, client)
    other_id = add_record(app, title="用同一個檔案")
    with app.app_context():
        db.session.add(PortfolioEvidence(portfolio_id=other_id, evidence_type="file", display_name="b.png", file_path=location))
        db.session.commit()
    with monkeypatch.context() as patch:
        patch.setattr(trash_service.review_snapshot_service, "is_submitted", lambda item: True)
        page = client.post("/student/trash", data={"action": "purge", "item": f"record:{record_id}"},
                           follow_redirects=True).get_data(as_text=True)
        assert "不能永久刪除" in page
    with app.app_context():
        assert db.session.get(Portfolio, record_id) is not None
    client.post("/student/trash", data={"action": "purge", "item": f"record:{record_id}"})
    assert _file_exists(app, location)
