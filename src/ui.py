"""Presentation-only dashboard components. No collection, persistence or ML."""
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

ASSETS = Path(__file__).resolve().parents[1] / "assets"
ICONS = {
    "activity": '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
    "cpu": '<rect x="6" y="6" width="12" height="12" rx="3"/><path d="M9 1v4m6-4v4M9 19v4m6-4v4M1 9h4m-4 6h4m14-6h4m-4 6h4"/><rect x="9" y="9" width="6" height="6" rx="1"/>',
    "memory": '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M7 10v4m5-4v4m5-4v4M7 18v3m5-3v3m5-3v3"/>',
    "alert": '<path d="m12 3 10 17H2L12 3Z"/><path d="M12 9v5m0 3v.1"/>',
    "layers": '<path d="m12 3 10 5-10 5L2 8l10-5Zm-10 9 10 5 10-5M2 16l10 5 10-5"/>',
    "shield": '<path d="m12 2 8 3v6c0 5-4 8-8 11-4-3-8-6-8-11V5l8-3Z"/><path d="m8 12 3 3 5-6"/>',
}


def icon(name):
    return f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>'


def html(markup):
    st.markdown(markup, unsafe_allow_html=True)


def inject_theme():
    html(f"<style>{(ASSETS / 'dashboard.css').read_text(encoding='utf-8')}</style>")


def brand():
    html(f'<div class="brand"><div class="brand-mark">{icon("layers")}</div>'
         '<div><div class="brand-name">Process<span> Observatory</span></div>'
         '<div class="brand-sub">INTELLIGENT SYSTEM MONITORING</div></div></div>')


def heading(title, subtitle, eyebrow="WORKSPACE"):
    html(f'<div class="page-heading"><div class="eyebrow">{escape(eyebrow)}</div>'
         f'<h1>{escape(title)}</h1><p>{escape(subtitle)}</p></div>')


def section(title, note=""):
    html(f'<div class="section-heading"><h2>{escape(title)}</h2><span>{escape(note)}</span></div>')


def metric(label, value, note, symbol, alert=False):
    html(f'<div class="glass metric-card{" alert" if alert else ""}">'
         f'<div class="metric-top">{escape(label)}<div class="icon-tile">{icon(symbol)}</div></div>'
         f'<div class="metric-value">{escape(str(value))}</div>'
         f'<div class="metric-note">{escape(note)}</div></div>')


def globe():
    if hasattr(st, "iframe"):
        st.iframe(ASSETS / "globe.html", height=390,
                  alt="Decorative rotating purple globe; not network traffic or process locations.", tab_index=-1)
    else:
        components.html((ASSETS / "globe.html").read_text(encoding="utf-8"), height=390, scrolling=False)


def system_cards(processes, cpu, memory, running, metadata, interval):
    status = "Collecting" if running else "Stopped"
    cpu_text = "—" if pd.isna(cpu) else f"{cpu:,.1f}%"
    memory_text = "—" if pd.isna(memory) else f"{memory:,.0f} MB"
    html(f'<div class="glass system-card"><div class="card-head"><div><div class="card-title">Local system</div>'
         f'<div class="card-sub">Process resource telemetry</div></div><span class="pill {"active" if running else "paused"}">{status}</span></div>'
         f'<div class="resource-row"><span>Observed processes</span><strong>{processes:,}</strong></div>'
         f'<div class="resource-row"><span>CPU · process total</span><strong>{cpu_text}</strong></div>'
         f'<div class="resource-row"><span>Memory · RSS total</span><strong>{memory_text}</strong></div>'
         f'<div class="card-foot">Sampling every {interval:g}s · read-only access</div></div>')
    model_status = "Model ready" if metadata else "Not trained"
    version = escape(metadata["model_version"][:8]) if metadata else "Awaiting baseline training"
    html(f'<div class="glass engine-card"><div class="card-head"><div class="card-title">Detection engine</div><div class="icon-tile">{icon("cpu")}</div></div>'
         f'<div class="engine-name">Isolation Forest</div><span class="pill">{model_status}</span>'
         f'<div class="card-foot">{version}</div><div class="engine-tags"><span>6 resource features</span><span>Local inference</span></div></div>')


def observation_gauge(stats):
    total, scored, anomalies = stats["observations"], stats["scored"], stats["anomalies"]
    normal, unscored = scored - anomalies, total - scored
    colors = ("#ad75f5", "#ed8de6", "#3d324e")
    segments, offset = [], 0
    for count, color in zip((normal, anomalies, unscored), colors):
        percent = 100 * count / total if total else 0
        if percent:
            segments.append(f'<path d="M25 130 A105 105 0 0 1 235 130" pathLength="100" fill="none" stroke="{color}" stroke-width="19" stroke-dasharray="{percent} {100-percent}" stroke-dashoffset="{-offset}"/>')
        offset += percent
    coverage = f"{scored / total:.0%}" if total else "—"
    rows = "".join(
        f'<div class="legend-row"><span class="legend-label"><i class="legend-dot" style="background:{color}"></i>{label}</span><strong>{count:,}</strong></div>'
        for label, count, color in zip(("Normal", "Anomalous", "Not trained"), (normal, anomalies, unscored), colors)
    )
    html('<div class="glass"><div class="card-head"><div><div class="card-title">Observation status</div>'
         '<div class="card-sub">Last 24 hours</div></div>'
         f'<div class="icon-tile">{icon("shield")}</div></div>'
         f'<svg class="gauge" viewBox="0 0 260 155" role="img" aria-label="{scored} of {total} observations scored">'
         '<path d="M25 130 A105 105 0 0 1 235 130" fill="none" stroke="#251c32" stroke-width="19"/>'
         + "".join(segments) +
         f'<text x="130" y="106" text-anchor="middle" fill="#f1e7ff" font-size="33" font-family="Segoe UI, sans-serif">{coverage}</text>'
         '<text x="130" y="129" text-anchor="middle" fill="#9e8cb5" font-size="11">scored observations</text></svg>'
         + rows + '<div class="card-foot">An anomaly is an unusual observation, not a malware verdict.</div></div>')


def chart_spec(time_column, feature, color):
    """Vega-Lite specification with tooltips showing the actual input rows."""
    return {
        "height": 170, "background": "transparent",
        "encoding": {
            "x": {"field": time_column, "type": "temporal", "title": None, "scale": {"type": "utc"},
                  "axis": {"format": "%H:%M", "labelColor": "#8d809f", "grid": False, "tickCount": 5}},
            "y": {"field": feature, "type": "quantitative", "title": None,
                  "scale": {"zero": True}, "axis": {"labelColor": "#8d809f", "gridColor": "#ba99f00c", "tickCount": 4}},
            "tooltip": [
                {"field": "time_utc", "type": "nominal", "title": "Time (UTC)"},
                {"field": feature, "type": "quantitative", "title": "CPU (%)" if feature == "cpu_percent" else "RSS (MB)", "format": ",.2f"},
            ],
        },
        "layer": [
            {"mark": {"type": "area", "color": {
                "gradient": "linear", "x1": 0, "y1": 0, "x2": 0, "y2": 1,
                "stops": [{"offset": 0, "color": color + "55"}, {"offset": 1, "color": color + "00"}],
            }}},
            {"mark": {"type": "line", "color": color, "strokeWidth": 2,
                      "point": {"filled": True, "size": 12}}},
        ],
        "config": {"view": {"stroke": None}, "axis": {"domain": False, "ticks": False, "labelFontSize": 10}},
    }


def resource_charts(frame, time_column, key_prefix="resources", note="Last 24 hours · UTC"):
    columns = st.columns(2, gap="medium")
    for column, feature, title, unit, color in zip(
        columns, ("cpu_percent", "memory_rss_mb"), ("CPU activity", "Memory usage"),
        ("%", "MB"), ("#b68aff", "#e291ef"),
    ):
        with column, st.container(key=f"panel-{key_prefix}-{feature}"):
            section(title, note)
            valid = frame[feature].dropna() if feature in frame else pd.Series(dtype=float)
            if frame.empty or valid.empty:
                html('<div class="empty-chart"><strong>Waiting for measurements</strong>'
                     '<p>Start monitoring to see resource activity.</p></div>')
                continue
            plotted = frame[[time_column, feature]].copy()
            plotted[time_column] = pd.to_datetime(plotted[time_column], utc=True)
            plotted["time_utc"] = plotted[time_column].dt.strftime("%Y-%m-%d %H:%M:%S")
            plotted = plotted.sort_values(time_column)
            latest = plotted[feature].iloc[-1]
            shown = "—" if pd.isna(latest) else f"{latest:,.1f} {unit}"
            html(f'<div class="chart-summary"><strong>{shown}</strong><span>Latest chart point</span></div>')
            st.vega_lite_chart(plotted, chart_spec(time_column, feature, color), use_container_width=True, theme=None)


def alert_feed(rows):
    if not rows:
        shield = icon("shield").replace("<svg ", '<svg width="28" height="28" ')
        html(f'<div class="empty-alert"><div style="color:#b28be7">{shield}</div>'
             '<p>No scored anomalies in the last 24 hours.</p></div>')
        return
    for row in rows[:4]:
        name = escape(str(row["process_name"]))
        when = escape(str(row["collected_at_utc"])[11:19])
        html(f'<div class="alert-item"><div class="icon-tile">{icon("alert")}</div>'
             f'<div class="alert-copy"><div class="alert-name">{name}</div>'
             f'<div class="alert-detail">PID {int(row["pid"])} · {when} UTC</div></div>'
             f'<span class="alert-score">{row["anomaly_score"]:.4f}</span></div>')
