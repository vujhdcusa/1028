"""電子獎狀下線後，不得重新出現舊版的管理開關或路由。"""
from app import create_app
from app.services.feature_switches import SWITCHES


def test_retired_certificate_switch_and_routes_are_absent(tmp_path):
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                      "UPLOAD_FOLDER": str(tmp_path)})
    assert "e_certificate" not in SWITCHES
    assert not any(rule.rule.startswith("/admin/e-certificate") for rule in app.url_map.iter_rules())
