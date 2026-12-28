# Codex CLI Implementation Specification

Codex CLI Implementation Specification

AI-Based Process Anomaly Detection and Operating System Resource Monitoring System

BSAI 5th Semester | Python + Streamlit + psutil + scikit-learn + SQLite

Purpose: Give this document to Codex CLI as the complete build brief. Deliver a functional, tested local application, not only a proposal.


## 1. Product goal

Build a local, read-only process-monitoring dashboard that periodically samples OS processes, stores resource-usage measurements, trains an Isolation Forest anomaly detector on collected samples, and highlights unusual process observations with explainable metrics. Anomaly is NOT a malware verdict.


## 2. Mandatory MVP

- Live process table: timestamp, PID, name, CPU %, RSS memory MB, thread count, process age seconds, read/write bytes per second (where supported), and anomaly status.
- Background sampling at configurable interval (default 5 seconds), with clean start/stop and no duplicate collectors.
- Store observations and model metadata in SQLite; show last 24 hours of history.
- Data validation: skip inaccessible/exited processes safely; represent unavailable I/O as missing, never as fabricated zero.
- Train an Isolation Forest on historical observations using an explicit Train button; show model version, training time, sample count, and feature list.
- Run inference on subsequent samples; display decision score and normal/anomalous status. Before training, show 'Not trained' rather than invented predictions.
- Streamlit dashboard with filters, summary metrics, CPU/memory charts, anomaly table, and CSV export.
- Configurable sampling interval and anomaly contamination; persist settings safely.
- Generate reproducible demo data and controlled CPU/memory stress samples for testing; stress tools must be opt-in, bounded, and easy to stop.
- Unit tests, README, requirements.txt or pyproject.toml, .gitignore, and a one-command run path.

## 3. Technical architecture

Collector (psutil) -> feature normalization -> SQLite repository -> ML training/inference (scikit-learn) -> Streamlit UI. Separate UI from data collection, persistence, and ML logic. Target Windows and Linux where psutil supports fields; gracefully degrade when metrics are unavailable.


## 4. Suggested repository layout

- app.py - Streamlit entry point
- src/config.py - settings and paths
- src/collector.py - safe process sampler
- src/features.py - feature schema, preprocessing, rates
- src/database.py - SQLite schema and repository
- src/model.py - train/save/load/predict Isolation Forest pipeline
- src/service.py - sampling orchestration
- src/demo_data.py - deterministic synthetic demo generator
- tests/test_features.py
- tests/test_collector.py
- tests/test_model.py
- tests/test_database.py
- README.md; requirements.txt; .gitignore; data/ (ignored); models/ (ignored)

## 5. Database and feature contract

- process_samples: id, collected_at_utc, pid, process_name, cpu_percent, memory_rss_mb, thread_count, process_age_seconds, disk_read_bps nullable, disk_write_bps nullable, anomaly_score nullable, anomaly_label nullable, model_version nullable.
- models: model_version, trained_at_utc, training_rows, feature_names_json, contamination, artifact_path.
- settings: key, value. Index samples by collected_at_utc and (pid, collected_at_utc).
- Use UTC timestamps and parameterized SQL. Process identity for rates should use PID plus process creation time to avoid PID-reuse errors.
- Use numeric features: cpu_percent, memory_rss_mb, thread_count, process_age_seconds, disk_read_bps, disk_write_bps. Use an sklearn Pipeline with SimpleImputer(strategy='median'), StandardScaler, and IsolationForest(random_state=42).
- Compute I/O rates from counter deltas divided by elapsed seconds; first observation has missing rates. Avoid treating counter resets as negative rates.
- Do not train on PID or process name. Process-specific baselines are optional future enhancement; note global-model limitations.

## 6. Detection behavior and evaluation

- Use IsolationForest.predict: -1 anomalous, +1 normal; store decision_function score (lower means more unusual).
- Require a configurable minimum number of training samples (default 200); show clear validation messages if insufficient.
- Explain an alert with its measured values and optionally their deviation from training medians; do not claim causal diagnosis.
- Show counts and anomaly rate; report precision/recall/F1 only when labeled evaluation data exists. Otherwise report anomaly counts and manually reviewed examples.
- Provide deterministic synthetic evaluation with labeled injected anomalies and make clear labels are synthetic, not proof of real-world accuracy.

## 7. Dashboard screens

- Overview: sample time, number of observed processes, CPU/memory summaries, recent anomalies.
- Processes: sortable/filterable table and selected-process history.
- Anomalies: timestamp, PID, name, score, key resource values, CSV export.
- Model: training button, dataset size, status, contamination slider, metadata.
- Settings: sample interval and retention controls; display permissions/metric limitations.

## 8. Safety, performance, and quality requirements

- Read-only monitoring: never kill, suspend, modify, or inject into processes.
- Handle psutil.NoSuchProcess, AccessDenied, ZombieProcess and platform-specific missing counters.
- Do not require administrator privileges; document that visibility may be reduced without them.
- Do not collect command-line arguments, environment variables, file contents, or private network payloads.
- Limit database growth using configurable retention (default 7 days); batch writes and keep UI responsive.
- Use Python logging; avoid secrets and personal data in logs. Validate config and protect model loading from arbitrary untrusted files.
- Keep demo mode visibly distinct from real system monitoring.

## 9. Acceptance criteria

- Fresh setup installs dependencies and starts with: python -m streamlit run app.py.
- Dashboard works without a trained model and clearly says 'Not trained'.
- Sampling persists data and survives inaccessible or disappearing processes without crashing.
- After >=200 samples, training produces a versioned local model; new samples receive anomaly labels and scores.
- History, filtering, charts and CSV export work with real stored observations.
- Demo mode reliably produces at least one anomalous observation after model training.
- All tests pass with pytest -q; README includes setup, architecture, demo, limitations, and screenshots guidance.

## 10. Recommended implementation sequence

- Phase 1: scaffold project, config, SQLite schema, collector, unit tests.
- Phase 2: feature engineering and safe sampling service; demonstrate real observations.
- Phase 3: Isolation Forest pipeline, model metadata, deterministic synthetic dataset, tests.
- Phase 4: Streamlit UI, history, filtering, charts, export.
- Phase 5: error handling, retention, documentation, acceptance-test walkthrough.

## 11. Paste this instruction into Codex CLI

Read the attached project specification carefully and implement the complete MVP in this repository. First inspect the current files and make a short implementation plan. Then create the project incrementally, run tests, fix errors, and verify that `python -m streamlit run app.py` works. Follow the stated architecture, feature schema, security constraints, and acceptance criteria. Do not fabricate process metrics, model predictions, or evaluation scores. Use real psutil data in live mode and clearly labeled synthetic data in demo mode. Write a thorough README with exact setup and usage instructions. At the end, summarize completed features, test results, remaining limitations, and commands to run the app. If anything in the specification is ambiguous, choose the simplest safe implementation and document the decision.


## 12. Quick-start commands

mkdir ai-process-anomaly-detector

cd ai-process-anomaly-detector

codex

python -m venv .venv

python -m pip install -r requirements.txt

python -m streamlit run app.py

pytest -q

Tip: Put this document in the project folder and tell Codex to read it. If your Codex setup cannot read DOCX directly, use the companion Markdown specification instead.

