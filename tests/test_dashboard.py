"""Smoke-test the bundled dashboard and account navigation."""
from streamlit.testing.v1 import AppTest

from carbonshift.accounts import register
from carbonshift.storage import FileStorage


def test_demo_dashboard_all_pages():
    dashboard = AppTest.from_file("dashboard/app.py").run(timeout=30)
    assert not dashboard.exception
    assert dashboard.metric[0].label == "Baseline"
    for page in [
        "Grid Intelligence", "Recommendations", "Experiments", "Machine Learning Overview",
        "Data & Assumptions", "Login", "Data Upload",
    ]:
        dashboard.radio[0].set_value(page).run(timeout=30)
        assert not dashboard.exception
        assert dashboard.main.title[0].value == page


def test_login_unlocks_csv_workspace_and_logout_locks_it(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("CARBONSHIFT_WORKSPACE_BACKEND", "filesystem")
    register(FileStorage(tmp_path), "demo-reviewer", "reviewer@example.org", "reviewer-test-password")
    dashboard = AppTest.from_file("dashboard/app.py").run(timeout=30)
    dashboard.radio[0].set_value("Data Upload").run(timeout=30)
    assert "Sign in" in dashboard.info[0].value
    dashboard.radio[0].set_value("Login").run(timeout=30)
    for field, value in zip(dashboard.text_input, ["demo-reviewer", "reviewer@example.org", "reviewer-test-password"],
                            strict=True):
        field.set_value(value)
    dashboard.button[0].click().run(timeout=30)
    assert not dashboard.exception
    assert dashboard.success[0].value == "Signed in as demo-reviewer."
    dashboard.radio[0].set_value("Data Upload").run(timeout=30)
    assert dashboard.get("file_uploader")
    dashboard.radio[0].set_value("Login").run(timeout=30)
    dashboard.button[0].click().run(timeout=30)
    dashboard.radio[0].set_value("Data Upload").run(timeout=30)
    assert "Sign in" in dashboard.info[0].value
