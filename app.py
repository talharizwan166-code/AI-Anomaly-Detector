"""Streamlit dashboard: python -m streamlit run app.py."""
from datetime import timedelta
import logging

import pandas as pd
import streamlit as st

from src.config import Settings, default_root
from src.demo_data import evaluate_synthetic
from src.features import FEATURE_NAMES, utc_iso, utc_now
from src.presentation import csv_bytes, display_frame
from src.service import MonitoringService
from src import ui

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
st.set_page_config(page_title="Process Observatory", page_icon="◉", layout="wide", initial_sidebar_state="collapsed")
ui.inject_theme()


@st.cache_resource
def get_service(root, mode):
    return MonitoringService(root, mode)


with st.container(key="topbar"):
    identity, navigation, badge = st.columns([3, 6, 1.2], vertical_alignment="center")
    with identity:
        ui.brand()
    with navigation:
        page = st.radio(
            "Workspace", ["Overview", "Processes", "Anomalies", "Model", "Settings"],
            horizontal=True, key="page", label_visibility="collapsed",
        )
    with badge:
        ui.html('<div class="local-badge"><i></i> LOCAL ONLY</div>')

with st.container(key="controls"):
    hint, source, start_column, stop_column = st.columns([3.6, 3.8, 1.2, 1.2], vertical_alignment="center")
    with hint:
        ui.html('<div class="control-label">SYSTEM INTELLIGENCE / PROCESS MONITORING</div>')
    with source:
        mode_name = st.radio(
            "Data source", ["Live system", "Synthetic demo"], horizontal=True, key="mode",
            label_visibility="collapsed",
        )
    mode = "demo" if mode_name == "Synthetic demo" else "live"
    service = get_service(default_root(), mode)
    repository = service.repository
    previous_mode = st.session_state.get("previous_mode")
    if previous_mode and previous_mode != mode:
        get_service(default_root(), previous_mode).stop()
    st.session_state["previous_mode"] = mode
    if start_column.button("Start", key="start", type="primary", use_container_width=True, help="Start read-only background sampling"):
        service.start()
    if stop_column.button("Stop", key="stop", use_container_width=True, help="Stop sampling after the current batch"):
        if not service.stop():
            st.warning("Stopping after the current batch completes.")

if mode == "demo":
    st.warning("SYNTHETIC DEMO — generated resource values, separate database and model.")


COLUMN_CONFIG = {
    "collected_at_utc": st.column_config.TextColumn("Collected at (UTC)"),
    "pid": st.column_config.NumberColumn("PID", format="%d"),
    "process_name": st.column_config.TextColumn("Process"),
    "cpu_percent": st.column_config.NumberColumn("CPU (%)", format="%.2f"),
    "memory_rss_mb": st.column_config.NumberColumn("RSS (MB)", format="%.2f"),
    "thread_count": st.column_config.NumberColumn("Threads", format="%d"),
    "process_age_seconds": st.column_config.NumberColumn("Age (s)", format="%.1f"),
    "disk_read_bps": st.column_config.NumberColumn("Read (B/s)", format="%.1f"),
    "disk_write_bps": st.column_config.NumberColumn("Write (B/s)", format="%.1f"),
    "anomaly_score": st.column_config.NumberColumn("Decision score", format="%.4f"),
    "status": st.column_config.TextColumn("Status"),
    "model_version": st.column_config.TextColumn("Model version"),
    "anomaly_label": st.column_config.NumberColumn("Label", format="%d"),
}


def table_and_export(frame, label, key):
    order = ["process_name", "pid", "status", "cpu_percent", "memory_rss_mb", "thread_count",
             "anomaly_score", "disk_read_bps", "disk_write_bps", "process_age_seconds",
             "collected_at_utc", "model_version", "anomaly_label"]
    st.dataframe(frame, use_container_width=True, hide_index=True, column_config=COLUMN_CONFIG,
                 column_order=[column for column in order if column in frame])
    st.download_button(label, data=csv_bytes(frame), file_name=f"{mode}-{key}.csv",
                       mime="text/csv", key=f"export-{key}")


def overview(since, settings, metadata):
    ui.heading("Dashboard overview", "A clearer view of your system. Real-time resources, intelligent anomaly detection.", "YOUR SYSTEM, IN FOCUS")
    latest = display_frame(repository.latest_batch())
    stats, chart = repository.history_summary(since)
    cpu = latest["cpu_percent"].sum(min_count=1) if not latest.empty else float("nan")
    memory = latest["memory_rss_mb"].sum(min_count=1) if not latest.empty else float("nan")
    with st.container(key="hero"):
        left, middle, right = st.columns([1, 1.65, 1], gap="medium")
        with left:
            ui.system_cards(len(latest), cpu, memory, service.running, metadata, settings.sample_interval)
        with middle:
            ui.globe()
        with right:
            ui.observation_gauge(stats)
    rate = stats["anomalies"] / stats["scored"] if stats["scored"] else None
    cards = st.columns(4, gap="medium")
    with cards[0]:
        ui.metric("Observed processes", f"{len(latest):,}", "Latest stored batch", "layers")
    with cards[1]:
        ui.metric("Resource observations", f"{stats['observations']:,}", "Collected in the last 24 hours", "activity")
    with cards[2]:
        ui.metric("Anomaly alerts", f"{stats['anomalies']:,}", "Unusual observations · last 24h", "alert", alert=True)
    with cards[3]:
        ui.metric("Anomaly rate", f"{rate:.1%}" if rate is not None else "—",
                  "Among scored observations" if rate is not None else "Available after model training", "shield")
    ui.resource_charts(pd.DataFrame(chart), "timestamp", note="24h history · UTC")
    st.caption("Charts refresh every 3s and average per-batch totals by minute. One logical CPU core = 100%; summed RSS may include shared memory more than once.")
    process_column, alert_column = st.columns([1.8, 1], gap="medium")
    with process_column, st.container(key="panel-overview-processes"):
        ui.section("Process monitor", "Latest batch · top 8 by CPU")
        if latest.empty:
            st.info("Click Start to collect observations. A model is optional for monitoring.")
        else:
            preview = latest[["process_name", "pid", "cpu_percent", "memory_rss_mb", "status"]].head(8)
            st.dataframe(preview, hide_index=True, use_container_width=True, column_config=COLUMN_CONFIG)
            st.caption(f"Last batch: {latest['collected_at_utc'].iloc[0]} · {service.last_skipped} inaccessible/invalid processes skipped on the last pass.")
    with alert_column, st.container(key="panel-overview-alerts"):
        ui.section("Recent anomaly alerts", "Last 24h")
        ui.alert_feed(repository.samples(since=since, anomalies_only=True, limit=4))
        st.caption("Inspect measured values and export observations in Anomalies.")


def processes(since):
    ui.heading("Process monitoring", "Every visible process. Every available measurement. One place to investigate.")
    with st.container(key="panel-processes"):
        ui.section("Live process table", "Latest stored batch")
        name_column, status_column = st.columns([2, 1])
        query = name_column.text_input("Filter process name", key="process-query", placeholder="Search process names…")
        status = status_column.selectbox("Anomaly status", ["All", "Anomalous", "Normal", "Not trained"], key="process-status")
        latest = display_frame(repository.latest_batch())
        if latest.empty:
            st.info("No recent samples. Start the collector.")
            return
        filtered = latest[latest["process_name"].str.contains(query, case=False, regex=False)]
        if status != "All":
            filtered = filtered[filtered["status"] == status]
        if filtered.empty:
            st.info("No processes match these filters.")
        table_and_export(filtered, "Export visible processes", "processes")
        st.caption("Click a column heading to sort. First observations have missing CPU and I/O rates.")
    with st.container(key="panel-process-history"):
        ui.section("Process history", "Last 24 hours")
        options = sorted({(int(row.pid), row.process_name) for row in latest.itertuples()})
        selected = st.selectbox("Process history · last 24h", options,
                                format_func=lambda item: f"{item[0]} · {item[1]}", key=f"selected-{mode}")
    if selected:
        history = display_frame(repository.samples(since=since, pid=selected[0], limit=20_000))
        ui.resource_charts(history, "collected_at_utc", key_prefix="process-history")
        with st.expander("Observation history and CSV", expanded=False):
            table_and_export(history, "Export process history", "process-history")
        st.caption("History groups by PID and can span reused PIDs. Rates use PID plus creation time. Table/export contains at most the newest 20,000 matching observations.")


def anomalies(since):
    ui.heading("Anomaly alerts", "Investigate unusual activity with the measured values behind every observation.")
    stats, _ = repository.history_summary(since)
    columns = st.columns(3, gap="medium")
    with columns[0]:
        ui.metric("Anomalous observations", f"{stats['anomalies']:,}", "Last 24 hours", "alert", alert=True)
    with columns[1]:
        ui.metric("Scored observations", f"{stats['scored']:,}", "Predictions from trained models", "layers")
    with columns[2]:
        rate = stats["anomalies"] / stats["scored"] if stats["scored"] else None
        ui.metric("Anomaly rate", f"{rate:.1%}" if rate is not None else "—", "Among scored observations", "activity")
    with st.container(key="panel-anomalies"):
        ui.section("Alert history", "Last 24 hours · lower scores are more unusual")
        name = st.text_input("Filter anomalous process name", key="anomaly-query", placeholder="Search anomalous processes…")
        frame = display_frame(repository.samples(since=since, anomalies_only=True, name=name, limit=20_000))
        if frame.empty:
            st.info("No matching scored anomalies. Train a model and collect subsequent samples.")
        else:
            table_and_export(frame, "Export matching anomalies", "anomalies")
            selected = st.selectbox("Inspect observation", list(range(len(frame))), format_func=lambda i: (
                f"{frame.iloc[i]['collected_at_utc']} · PID {frame.iloc[i]['pid']} · {frame.iloc[i]['process_name']}"
            ), key="inspect-anomaly")
            row = frame.iloc[selected]
            st.markdown(f"**Measured values · decision score {row['anomaly_score']:.4f}**")
            st.dataframe(pd.DataFrame({"Feature": FEATURE_NAMES, "Measured value": [row[name] for name in FEATURE_NAMES]}), hide_index=True)
        st.caption("Table/export includes at most the newest 20,000 matches. These measurements do not diagnose a cause. Global-model anomalies may reflect normal differences between process types.")


def model_page(settings):
    ui.heading("Detection intelligence", "Train on your observations. Understand what the model sees.", "ISOLATION FOREST")
    training_column, detail_column = st.columns([1.25, 1], gap="medium")
    with training_column, st.container(key="panel-model-training"):
        ui.section("Train your model", "Explicit training · local execution")
        count = repository.count_samples()
        st.metric("Stored training candidates", f"{count:,}")
        st.caption(f"Requires {settings.min_training_samples:,} valid samples. Uses the newest {max(50_000, settings.min_training_samples):,} retained samples at most.")
        if mode == "demo":
            st.caption("Demo walkthrough: seed a baseline, Train model, then Start to score injected anomalies.")
            if st.button("Seed 600 baseline samples", key="seed", use_container_width=True):
                service.seed_demo()
                st.success("Added 600 synthetic baseline observations. Train, then Start to score new injected anomalies.")
        contamination = st.slider(
            "Anomaly contamination for next training", min_value=0.001, max_value=0.5,
            value=float(settings.contamination), step=0.001, format="%.3f", key=f"contamination-{mode}",
        )
        st.caption("Controls the fitted anomaly threshold; this is not a probability of malware.")
        if st.button("Train model", key="train", disabled=service.training, type="primary", use_container_width=True):
            service.update_settings(Settings(**{**settings.as_dict(), "contamination": contamination}))
            service.start_training()
        if service.training:
            st.info("Training in the background. Monitoring continues with the previous model, if available.")
        if service.training_error:
            st.error(service.training_error)
    with detail_column, st.container(key="panel-model-details"):
        ui.section("Model details", "Active version")
        metadata = service.model.metadata
        if metadata:
            st.success("Trained · new observations receive predictions")
            st.json({"version": metadata["model_version"], "trained_at_utc": metadata["trained_at_utc"],
                     "training_samples": metadata["training_rows"], "contamination": metadata["contamination"],
                     "features": FEATURE_NAMES})
        else:
            st.info("Not trained. Samples have no anomaly label or decision score.")
            st.markdown("**Six resource features**")
            st.dataframe(pd.DataFrame({"Feature": FEATURE_NAMES}), hide_index=True, use_container_width=True)
        st.caption("Median imputation → standard scaling → Isolation Forest (random_state=42). All-missing features use the imputer's zero fallback only inside the model; stored/displayed values stay missing.")
    st.caption("Models describe a global population, not each process's personal baseline. Retraining never rewrites past predictions.")
    if mode == "demo" and metadata:
        with st.container(key="panel-model-evaluation"):
            ui.section("Synthetic evaluation", "Held-out, labeled observations")
            if st.button("Evaluate held-out synthetic labels", key="evaluate"):
                st.session_state[f"evaluation-{mode}"] = (metadata["model_version"], evaluate_synthetic(service.model))
            evaluation = st.session_state.get(f"evaluation-{mode}")
            if evaluation and evaluation[0] == metadata["model_version"]:
                st.warning("Synthetic precision/recall/F1 describe injected demo anomalies only. They are not evidence of real-world detection accuracy.")
                st.json(evaluation[1])
    elif mode == "live":
        st.caption("Real observations have no ground-truth labels: no precision, recall or F1 is claimed.")


def settings_page(settings):
    ui.heading("Workspace settings", "Control collection, retention, and your local monitoring environment.")
    controls, details = st.columns([1, 1], gap="medium")
    with controls, st.container(key="panel-settings"):
        ui.section("Collection and retention")
        with st.form(f"settings-{mode}"):
            interval = st.number_input("Sample interval (seconds)", 1.0, 60.0, float(settings.sample_interval), 1.0, key=f"interval-{mode}")
            retention = st.number_input("Retention (days)", 1, 30, settings.retention_days, key=f"retention-{mode}")
            minimum = st.number_input("Minimum training samples", 20, 100_000, settings.min_training_samples, 20, key=f"minimum-{mode}")
            if st.form_submit_button("Save settings", type="primary", use_container_width=True):
                try:
                    service.update_settings(Settings(sample_interval=interval, contamination=service.settings.contamination,
                                                     retention_days=int(retention), min_training_samples=int(minimum)))
                    st.success("Settings saved. Older observations were pruned; collection changes apply by the next cycle.")
                except (ValueError, OSError) as error:
                    st.error(str(error))
    with details, st.container(key="panel-permissions"):
        ui.section("Permissions and metric limitations")
        st.markdown(
            "- Administrator privileges are not required; some processes may be inaccessible.\n"
            "- First-observation CPU and I/O rates are missing; unsupported counters remain missing.\n"
            "- CPU is per-core, so multithreaded workloads may exceed 100%.\n"
            "- No command lines, environments, file contents or network payloads are collected.\n"
            "- Stop monitoring with Stop. Closing a browser does not stop collection; Ctrl+C exits the server.\n"
            "- Start/stop controls are shared by sessions using this server and source. Switching sources stops the previous collector.\n"
            "- Retention removes old observations; SQLite may retain its file size while reusing freed space.\n"
            "- Model artifacts must remain trusted local files."
        )
    with st.container(key="panel-stress"):
        ui.section("Optional bounded stress tool", "Explicit opt-in only")
        st.caption("Run in a separate terminal while Live monitoring is collecting. Maximum: 60 seconds, one CPU thread, 256 MB. Ctrl+C stops the workload.")
        st.code("python -m src.stress --confirm --cpu --memory-mb 64 --seconds 10", language="bash")


@st.fragment(run_every=3)
def workspace():
    settings = service.settings
    since = utc_iso(utc_now() - timedelta(hours=24))
    metadata = service.model.metadata
    state = "Collecting" if service.running else "Stopped"
    model_state = f"Model {metadata['model_version'][:8]}" if metadata else "Not trained"
    st.caption(f"{state} · {settings.sample_interval:g}s sampling · {model_state} · refreshes every 3s · UTC")
    if service.last_error:
        st.error(service.last_error)
    if service.model.load_error:
        st.warning(service.model.load_error)
    if page == "Overview":
        overview(since, settings, metadata)
    elif page == "Processes":
        processes(since)
    elif page == "Anomalies":
        anomalies(since)
    elif page == "Model":
        model_page(settings)
    elif page == "Settings":
        settings_page(settings)
    ui.html('<div class="footer-note"><span>PROCESS OBSERVATORY · LOCAL, READ-ONLY MONITORING</span>'
            '<span>An unusual observation is not a malware verdict.</span></div>')


workspace()
