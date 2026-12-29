import re
import subprocess
from types import SimpleNamespace

import pytest
from flask import render_template

from scripts.preview_developer_patch import ORIGINAL, ROOT, TEMPLATE, preview_heading
from scripts import preview_developer_patch as local_patch
from app.models import AuditLog, DeveloperOverride
from tests.test_four_role_walk_fixes import admin_client, walk_app
from tests.mobile_browser import browser, open_page  # noqa: F401


def test_preview_reads_project_template_without_changing_it():
    path = ROOT / TEMPLATE
    original_bytes = path.read_bytes()
    diff = preview_heading(path.read_text(encoding="utf-8"), "學習歷程展示")

    assert f"--- a/{TEMPLATE}" in diff
    assert "-      <h1>" in diff
    assert "+      <h1>學習歷程展示</h1>" in diff
    assert local_patch.COMMENT in diff
    assert path.read_bytes() == original_bytes


def test_preview_escapes_markup():
    diff = preview_heading(f"      {ORIGINAL}\n", "<b>課堂展示</b>")
    assert "&lt;b&gt;課堂展示&lt;/b&gt;" in diff


@pytest.mark.parametrize("heading", ["", "字" * 81, "第一行\n第二行", "{{ 1 + 1 }}", "{% raw %}"])
def test_preview_rejects_invalid_heading(heading):
    with pytest.raises(ValueError):
        preview_heading(f"{ORIGINAL}\n", heading)


@pytest.mark.parametrize("source", ["", f"{ORIGINAL}\n{ORIGINAL}\n"])
def test_preview_requires_one_exact_target(source):
    with pytest.raises(ValueError, match="唯一"):
        preview_heading(source, "展示")


@pytest.fixture
def local_template(tmp_path):
    path = tmp_path / TEMPLATE
    path.parent.mkdir(parents=True)
    source = f"<div>\r\n      {ORIGINAL}\r\n</div>\r\n".encode("utf-8")
    path.write_bytes(source)
    updated = local_patch.replace_heading(source.decode("utf-8"), "展示", "\r\n").encode("utf-8")
    return path, source, updated


def test_local_apply_saves_snapshot_and_restore_recovers_exact_bytes(tmp_path, local_template):
    path, source, updated = local_template
    code = local_patch.confirmation_code(source, updated)
    backup = local_patch.apply_heading(tmp_path, source, updated, code)
    assert backup.read_bytes() == source
    assert path.read_bytes() == updated
    local_patch.restore_heading(tmp_path)
    assert path.read_bytes() == source
    assert backup.read_bytes() == source


def test_local_apply_and_restore_protect_later_edits(tmp_path, local_template):
    path, source, updated = local_template
    code = local_patch.confirmation_code(source, updated)
    with pytest.raises(ValueError, match="確認碼"):
        local_patch.apply_heading(tmp_path, source, updated, "bad-code")
    assert path.read_bytes() == source
    changed = source + b"<!-- newer -->"
    path.write_bytes(changed)
    with pytest.raises(ValueError, match="已變更"):
        local_patch.apply_heading(tmp_path, source, updated, code)
    assert not (tmp_path / "instance").exists()
    path.write_bytes(source)
    local_patch.apply_heading(tmp_path, source, updated, code)
    newer = updated + b"<!-- newer -->"
    path.write_bytes(newer)
    with pytest.raises(ValueError, match="不符"):
        local_patch.restore_heading(tmp_path)
    assert path.read_bytes() == newer


def test_admin_can_preview_and_reset_without_changing_login():
    app = walk_app()
    client = admin_client(app)
    response = client.post("/admin/developer-preview", data={"heading": "<b>課堂展示</b>"})

    assert response.status_code == 200
    assert "<h1>&lt;b&gt;課堂展示&lt;/b&gt;</h1>" in response.text
    assert "程式差異" in response.text
    source = (ROOT / TEMPLATE).read_text(encoding="utf-8")
    actual_heading = local_patch.heading_target(source).group().rsplit("\n", 1)[-1].strip()
    assert actual_heading in client.get("/admin/developer-preview").text
    assert actual_heading in app.test_client().get("/login").text


def test_applied_heading_can_be_previewed_again(local_template):
    _, _, updated = local_template
    applied = updated.decode("utf-8").replace("\r\n", "\n")
    assert local_patch.current_heading(applied) == "展示"
    diff = preview_heading(applied, "下一個標題")
    assert "-      <h1>展示</h1>" in diff
    assert "+      <h1>下一個標題</h1>" in diff


def test_admin_preview_rejects_invalid_template_text():
    response = admin_client(walk_app()).post("/admin/developer-preview", data={"heading": "{{ 1 + 1 }}"})
    assert response.status_code == 400
    assert "不得含大括號" in response.text


def test_preview_requires_admin():
    app = walk_app()
    client = app.test_client()
    assert client.get("/admin/developer-preview").status_code in (302, 401)
    client.post("/login", data={"username": "walk-staff", "password": "test-password"})
    assert client.post("/admin/developer-preview", data={"heading": "展示"}).status_code == 403


def test_admin_downloads_exact_preview_as_applicable_patch(tmp_path):
    client = admin_client(walk_app())
    url = "/admin/developer-preview"
    heading = "課堂展示"
    preview = client.post(url, data={"heading": heading})
    fingerprint = re.search(r'name="fingerprint" value="([a-f0-9]{64})"', preview.text)[1]
    data = {"heading": heading, "action": "download", "fingerprint": fingerprint}
    response = client.post(url, data=data)

    assert response.status_code == 200
    assert response.headers["Content-Disposition"] == 'attachment; filename="login-heading.patch"'
    source = (ROOT / TEMPLATE).read_text(encoding="utf-8")
    assert response.text == preview_heading(source, heading)
    result = subprocess.run(["git", "apply", "--check"], cwd=ROOT, input=response.data, capture_output=True)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    assert (ROOT / TEMPLATE).read_text(encoding="utf-8") == source
    target = tmp_path / TEMPLATE
    target.parent.mkdir(parents=True)
    target.write_bytes(source.encode("utf-8"))
    for options in ([], ["--reverse", "--check"], ["--reverse"]):
        result = subprocess.run(
            ["git", "-c", "core.autocrlf=false", "apply", *options],
            cwd=tmp_path, input=response.data, capture_output=True,
        )
        assert result.returncode == 0, result.stderr.decode(errors="replace")
        if not options:
            assert f"<h1>{heading}</h1>" in target.read_text(encoding="utf-8")
    assert target.read_bytes() == source.encode("utf-8")

    stale = client.post(url, data={**data, "heading": "另一個標題"})
    assert stale.status_code == 409
    assert "重新檢查" in stale.text


def test_admin_must_confirm_again_after_template_changes_outside_diff(tmp_path, monkeypatch):
    from scripts import preview_developer_patch

    path = tmp_path / TEMPLATE
    path.parent.mkdir(parents=True)
    source = (ROOT / TEMPLATE).read_text(encoding="utf-8")
    path.write_text(source, encoding="utf-8")
    monkeypatch.setattr(preview_developer_patch, "ROOT", tmp_path)
    client = admin_client(walk_app())
    url = "/admin/developer-preview"
    heading = "專題展示"
    initial = client.post(url, data={"heading": heading})
    fingerprint = re.search(r'name="fingerprint" value="([a-f0-9]{64})"', initial.text)[1]

    updated = source + "\n{# 模板尾端新增說明 #}\n"
    path.write_text(updated, encoding="utf-8")
    assert preview_heading(source, heading) == preview_heading(updated, heading)
    response = client.post(url, data={"heading": heading, "action": "download", "fingerprint": fingerprint})
    assert response.status_code == 409
    assert "Content-Disposition" not in response.headers
    assert fingerprint not in response.text


def test_admin_dashboard_links_from_assistant_to_preview():
    client = admin_client(walk_app())
    page = client.get("/admin/dashboard")
    assert page.status_code == 200
    assert 'data-dev-agent-save' in page.text
    assert 'data-dev-agent-disable' in page.text
    assert "確認後可儲存到這個頁面" in page.text
    preview_url = re.search(r'href="([^"]+)" data-dev-agent-preview', page.text)[1]
    assert preview_url == "/admin/developer-preview"
    assert client.get(preview_url).status_code == 200


def test_non_admin_selection_panel_has_no_persistent_save_controls():
    app = walk_app()
    client = app.test_client()
    client.post("/login", data={"username": "walk-staff", "password": "test-password"})
    page = client.get("/staff/dashboard")
    assert page.status_code == 200
    assert 'data-dev-agent-save' not in page.text
    assert 'data-dev-agent-disable' not in page.text
    assert "預覽不會變更正式頁面" in page.text


def test_admin_can_save_and_read_page_override_and_audit_it():
    app = walk_app()
    client = admin_client(app)
    payload = {"path": "/admin/dashboard", "selector": "main#main-content > h1", "text": "測試總覽", "color": "#123456"}
    response = client.post("/admin/developer-overrides", data=payload)
    assert response.status_code == 200
    assert response.json["ok"] is True
    with app.app_context():
        row = DeveloperOverride.query.one()
        assert (row.path, row.selector, row.replacement_text, row.text_color, row.active) == (
            "/admin/dashboard", "main#main-content > h1", "測試總覽", "#123456", True,
        )
        assert AuditLog.query.filter_by(action="admin.developer_override.save").count() == 1
    read = client.get("/api/developer-overrides?path=/admin/dashboard")
    assert read.status_code == 200
    assert read.json["overrides"] == [{"selector": payload["selector"], "text": payload["text"], "color": payload["color"]}]


def test_developer_override_save_is_admin_only_and_validates_color():
    app = walk_app()
    staff = app.test_client()
    staff.post("/login", data={"username": "walk-staff", "password": "test-password"})
    assert staff.post("/admin/developer-overrides", data={
        "path": "/admin/dashboard", "selector": "h1", "text": "不應儲存",
    }).status_code == 403
    admin = admin_client(app)
    response = admin.post("/admin/developer-overrides", data={
        "path": "/admin/dashboard", "selector": "h1", "color": "red",
    })
    assert response.status_code == 400
    assert "顏色" in response.json["error"]


def test_admin_can_disable_saved_developer_override_and_audit_it():
    app = walk_app()
    client = admin_client(app)
    client.post("/admin/developer-overrides", data={
        "path": "/admin/dashboard", "selector": "main > h1", "text": "暫時標題",
    })
    response = client.post("/admin/developer-overrides", data={
        "path": "/admin/dashboard", "selector": "main > h1", "active": "false",
    })
    assert response.status_code == 200
    with app.app_context():
        assert DeveloperOverride.query.filter_by(path="/admin/dashboard", active=True).count() == 0
        assert AuditLog.query.filter_by(action="admin.developer_override.disable").count() == 1


@pytest.mark.parametrize(("role", "job_title"), [
    ("student", ""), ("teacher", ""), ("staff", "主任"), ("staff", "副主任"), ("staff", "科助"),
])
def test_other_roles_get_local_selection_but_not_admin_tools(role, job_title):
    app = walk_app()
    with app.test_request_context():
        user = SimpleNamespace(role=role, id=1, job_title=job_title)
        html = render_template("partials/assistant.html", user=user)
        assert "data-dev-agent-select" in html
        assert "data-dev-agent-cancel" in html
        assert "data-dev-agent-local-preview" in html
        assert "data-dev-agent-try" in html
        assert "data-dev-agent-undo" in html
        assert "data-dev-agent-change-color" in html
        assert "developer-agent.js" in html
        assert "data-dev-agent-speech" not in html
        assert "data-dev-agent-preview" not in html
        assert "data-dev-agent-workbench" not in html


@pytest.mark.parametrize("path", ["/admin/dashboard", "/admin/ai-overview", "/admin/programs"])
def test_admin_can_preview_text_and_color_then_undo(browser, path):
    client = admin_client(walk_app())
    with open_page(browser, client, path, width=1280, height=800) as page:
        page.locator("[data-assistant-toggle]").first.click()
        page.locator("[data-dev-agent-toggle]").click()
        assert page.locator("[data-assistant]").evaluate("el => el.classList.contains('is-developer-agent-open')")
        page.locator("[data-dev-agent-select]").click()
        target = (page.locator(".ov-guide h3").nth(1) if path.endswith("dashboard")
                  else page.locator('[data-brick="ai-on"] h2') if path.endswith("ai-overview")
                  else page.locator("[data-program-count]"))
        original = target.text_content()
        box = target.bounding_box()
        page.mouse.click(box["x"] + 8, box["y"] + 8)
        assert page.locator("[data-dev-agent-picker]").is_hidden()
        page.locator("[data-dev-agent-draft]").fill("僅為測試資料")
        page.locator("[data-dev-agent-change-color]").check()
        page.locator("[data-dev-agent-try]").click()
        assert target.text_content() == "僅為測試資料"
        assert target.evaluate("el => el.style.color") == "rgb(47, 102, 114)"
        page.locator("[data-dev-agent-undo]").click()
        assert target.text_content() == original
        assert target.evaluate("el => el.style.color") == ""


def test_role_workbench_has_four_examples_and_requires_admin():
    app = walk_app()
    client = admin_client(app)
    assert 'data-dev-agent-workbench' in client.get("/admin/dashboard").text
    response = client.get("/admin/developer-workbench")
    assert response.status_code == 200
    assert response.text.count('data-preview-target="page"') == 4
    assert response.text.count('data-preview-target="shared"') == 4
    assert "developer-workbench.js" in response.text
    assert client.post("/admin/developer-workbench").status_code == 405

    staff = app.test_client()
    staff.post("/login", data={"username": "walk-staff", "password": "test-password"})
    assert staff.get("/admin/developer-workbench").status_code == 403
