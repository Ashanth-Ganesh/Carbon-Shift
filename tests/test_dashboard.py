"""Smoke-test the bundled offline dashboard across all five pages."""
from streamlit.testing.v1 import AppTest


def test_demo_dashboard_all_pages():
    dashboard = AppTest.from_file("dashboard/app.py").run(timeout=30)
    assert not dashboard.exception
    assert dashboard.metric[0].label == "Baseline"
    for page in ["Grid Intelligence", "Recommendations", "Experiments", "Data & Assumptions"]:
        dashboard.radio[0].set_value(page).run(timeout=30)
        assert not dashboard.exception
        assert dashboard.main.title[0].value == page
