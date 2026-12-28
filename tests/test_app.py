import time
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def test_empty_app_and_all_screens(tmp_path, monkeypatch):
    monkeypatch.setenv("ANOMALY_DATA_ROOT", str(tmp_path))
    app = AppTest.from_file(APP_PATH, default_timeout=30).run()
    assert not app.exception
    assert any("Not trained" in caption.value for caption in app.caption)
    for page in ["Processes", "Anomalies", "Model", "Settings", "Overview"]:
        app.radio(key="page").set_value(page).run()
        assert not app.exception, page


def test_demo_ui_training_sampling_and_exports(tmp_path, monkeypatch):
    monkeypatch.setenv("ANOMALY_DATA_ROOT", str(tmp_path))
    app = AppTest.from_file(APP_PATH, default_timeout=30).run()
    app.radio(key="mode").set_value("Synthetic demo").run()
    app.radio(key="page").set_value("Model").run()
    app.button(key="seed").click().run()
    app.button(key="train").click().run()
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        app.run()
        if any("Trained" in message.value for message in app.success):
            break
        time.sleep(0.1)
    assert any("Trained" in message.value for message in app.success)
    try:
        app.button(key="start").click().run()
        time.sleep(0.3)
        for page in ["Overview", "Processes", "Anomalies"]:
            app.radio(key="page").set_value(page).run()
            assert not app.exception, page
            assert len(app.dataframe) > 0, page
        app.radio(key="page").set_value("Model").run()
        app.button(key="evaluate").click().run()
        assert not app.exception
        assert any("Synthetic precision" in warning.value for warning in app.warning)
    finally:
        app.button(key="stop").click().run()


def test_horizontal_navigation_settings_and_filtering(tmp_path, monkeypatch):
    from src.config import Settings
    from src.service import MonitoringService

    monkeypatch.setenv("ANOMALY_DATA_ROOT", str(tmp_path))
    service = MonitoringService(tmp_path, "demo")
    service.seed_demo()
    service.model.train(service.repository.samples(), Settings())
    service.sample_once()
    app = AppTest.from_file(APP_PATH, default_timeout=30).run()
    assert not app.sidebar.radio
    assert app.radio(key="page").proto.horizontal
    assert any("Dashboard overview" in item.value for item in app.markdown)
    app.radio(key="mode").set_value("Synthetic demo").run()
    app.radio(key="page").set_value("Processes").run()
    app.text_input(key="process-query").set_value("demo-worker-01").run()
    assert app.dataframe[0].value["process_name"].tolist() == ["demo-worker-01"]
    app.text_input(key="process-query").set_value("no-such-process").run()
    assert app.dataframe[0].value.empty
    assert any("No processes match" in item.value for item in app.info)
    app.radio(key="page").set_value("Anomalies").run()
    assert not app.dataframe[0].value.empty
    assert set(app.dataframe[0].value["anomaly_label"]) == {-1}
    assert len(app.get("download_button")) == 1
    app.text_input(key="anomaly-query").set_value("no-such-process").run()
    assert any("No matching" in item.value for item in app.info)
    app.radio(key="page").set_value("Settings").run()
    app.number_input(key="interval-demo").set_value(2.0)
    app.number_input(key="retention-demo").set_value(3)
    app.number_input(key="minimum-demo").set_value(240)
    next(button for button in app.button if button.label == "Save settings").click().run()
    assert not app.exception
    saved = service.repository.load_settings()
    assert saved.sample_interval == 2
    assert saved.retention_days == 3
    assert saved.min_training_samples == 240


def test_overview_untrained_and_html_process_names_are_escaped(tmp_path, monkeypatch):
    from src.database import Repository
    from src.demo_data import generate_demo
    from src.features import utc_now

    monkeypatch.setenv("ANOMALY_DATA_ROOT", str(tmp_path))
    repository = Repository(tmp_path / "data" / "live.sqlite3")
    rows, _ = generate_demo(1, start=utc_now())
    rows[0].update(process_name="<img src=x onerror=alert(1)>", anomaly_label=-1, anomaly_score=-0.2)
    repository.insert_samples(rows)
    app = AppTest.from_file(APP_PATH, default_timeout=30).run()
    assert not app.exception
    markup = "\n".join(element.value for element in app.markdown)
    assert "&lt;img src=x onerror=alert(1)&gt;" in markup
    assert "<img src=x onerror=alert(1)>" not in markup
    assert "Not trained" in markup
