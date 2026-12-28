# AI-Based Process Anomaly Detection System

A local, read-only process monitor built with Python, Streamlit, psutil, scikit-learn and SQLite. Collect process observations, train an Isolation Forest explicitly, and investigate unusual CPU, memory, thread, age and disk I/O measurements.

**An anomaly is an unusual observation, not a malware verdict or a causal diagnosis.**

For development instructions and a paste-ready implementation prompt, see [Complete design and implementation instructions for Codex CLI](CODEX_IMPLEMENTATION_GUIDE.md).

## Setup and run

Use 64-bit Python 3.11 or newer. Windows and Linux are supported by the implementation; this development environment is Windows with Python 3.14. No administrator access is required.

From this project directory:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

On Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open **http://127.0.0.1:8501**. The server binds to localhost and Streamlit usage telemetry is disabled. Nothing starts sampling until you click **Start**.

After activating your virtual environment, the one-command launch is:

```bash
python -m streamlit run app.py
```

On PowerShell, activation is optional; use `.venv\Scripts\python.exe` directly if execution policy blocks `Activate.ps1`. If `python` opens Microsoft Store or reports that it cannot run, use the full path to your installed `python.exe` to create the virtual environment. This machine's interpreter is:

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python314\python.exe" -m venv .venv
```

## Live monitoring

The dashboard uses a black-and-purple theme with horizontal navigation, glass cards, a locally rendered animated globe, and CPU/memory charts with UTC tooltips. The globe is decorative: it does not represent process locations or network traffic. It respects reduced-motion preferences and pauses animation when its document is hidden.

1. Keep **Live system** selected and click **Start**. The default interval is 5 seconds.
2. **Overview** shows the most recent observed process count, summed CPU and resident memory, recent anomalies, and minute-level charts over the last 24 hours.
3. **Processes** contains a sortable latest-batch table with process-name and anomaly-status filters. Select a process for its stored 24-hour history and download CSV.
4. Open **Model**. Collect at least 200 valid observations, preferably several minutes of representative activity. Adjust contamination if necessary and click **Train model**.
5. Training runs in the background. Metadata includes version, UTC training time, row count, contamination and the exact feature list. Once successful, subsequent samples receive scores and labels.
6. **Anomalies** shows measured values, model version and decision score, with filtering and CSV export.
7. **Settings** persists the sampling interval, minimum training count and retention. Saving retention removes observations older than the selected period immediately.
8. Click **Stop** to stop collection. Press **Ctrl+C** in the server terminal to exit the application.

Closing a browser tab does **not** stop the background collector. Start/stop controls are shared by browsers connected to this server. Switching data source stops the previous source's collector. Multiple app processes sharing a data directory cannot start duplicate collectors for the same source: an OS file lock guards collection and is automatically released if the process exits.

The model page's contamination setting persists when **Train model** is clicked. New sampling settings apply by the next collection cycle; training settings apply to the next training run.

## Reproducible demo

Demo and live data are physically isolated in different databases and model directories. Demo screens carry a visible **SYNTHETIC DEMO** banner.

1. Select **Synthetic demo**.
2. Open **Model** and click **Seed 600 baseline samples**.
3. Click **Train model** and wait for the trained status.
4. Click **Start**. Each synthetic batch contains 20 observations, including 3 injected high-resource anomalies.
5. Inspect **Overview**, **Processes**, and **Anomalies**. A model trained on the default seeded baseline detects injected anomalies.
6. On **Model**, click **Evaluate held-out synthetic labels** to compute precision, recall and F1 on a separate seeded dataset.

Alternatively, initialize and train only the demo store from a terminal:

```bash
python -m src.demo_data --evaluate
python -m streamlit run app.py
```

Select **Synthetic demo** after launch. The CLI inserts 600 baseline observations, trains on those observations, then stores 100 subsequent predictions containing injected anomalies. Repeating it appends data rather than deleting anything.

Generation uses fixed random seeds. `generate_demo()` also has a fixed default timestamp, allowing exact reproducibility in tests. Dashboard/CLI seeding uses current UTC timestamps so the demo appears in the 24-hour window. These measurements are entirely synthetic; the generator does not actually consume the resource quantities it displays.

Evaluation uses a separate seed and 400 labeled observations, including 60 injected anomalies. These labels and reported metrics are **synthetic**. They do not establish real-world accuracy. No precision/recall/F1 is displayed for unlabeled live observations.

## Optional bounded resource stress

To create actual resource activity, start **Live system** collection, then run this explicitly opted-in workload in a second terminal:

```bash
python -m src.stress --confirm --cpu --memory-mb 64 --seconds 10
```

- `--confirm` is mandatory; omitting it starts no workload.
- Duration must be 1–60 seconds.
- Memory allocation must be 0–256 MB.
- `--cpu` uses at most one busy Python thread with short yields.
- Press **Ctrl+C** to stop early. The process releases its own allocated memory when it exits.
- CPU-only and memory-only modes are supported. The tool never modifies other processes.
- Stress creates real samples but does not guarantee an anomaly: the outcome depends on the trained population and threshold.

Do not run a workload on a machine that cannot spare the selected resources.

## Architecture

```text
psutil ProcessCollector / explicitly synthetic DemoCollector
    -> validated features and counter-delta rates
    -> active model inference (or null predictions before training)
    -> batched SQLite observations
    -> Streamlit tables, charts, filtering and CSV

Retained SQLite observations -> explicit background training
    -> median imputer -> standard scaler -> Isolation Forest
    -> atomic versioned artifact + SQLite model metadata
    -> active model for subsequent observations
```

| File | Responsibility |
| --- | --- |
| `app.py` | Five dashboard screens and resource-cached services |
| `src/config.py` | Validated settings and live/demo paths |
| `src/collector.py` | Read-only process sampling and safe field access |
| `src/features.py` | Shared numeric schema, validation, UTC and rate calculations |
| `src/database.py` | SQLite schema, batch inserts, history, settings and retention |
| `src/model.py` | Training, atomic artifacts, verified loading and inference |
| `src/service.py` | Background workers, cross-process lock, start/stop and retries |
| `src/demo_data.py` | Seeded baseline, synthetic anomalies and labeled evaluation |
| `src/presentation.py` | Status formatting and CSV formula-escaping |
| `src/ui.py` | Dashboard cards, charts, alert presentation and safe HTML formatting |
| `assets/dashboard.css` | Responsive dark theme and horizontal navigation styling |
| `assets/globe.html` | Local canvas globe with projected 3D geometry and animation |
| `src/stress.py` | Explicitly opted-in bounded workload |
| `tests/` | Unit, integration and Streamlit AppTest coverage |
| `scripts/smoke_check.py` | Real HTTP server startup/health check |
| `scripts/verify_dashboard.py` | Optional desktop/mobile browser checks and screenshots |

The UI refreshes every three seconds using a Streamlit fragment; collection runs on a separate thread. Sampling and training do not call Streamlit APIs. Training swaps the active pipeline only after both the artifact and metadata are saved successfully. Existing samples retain the predictions and model versions they originally received.

## Data and model contract

The six features, in order, are:

1. `cpu_percent`
2. `memory_rss_mb`
3. `thread_count`
4. `process_age_seconds`
5. `disk_read_bps`
6. `disk_write_bps`

PID, process name and timestamps are never model features. The pipeline uses `SimpleImputer(strategy="median", keep_empty_features=True)`, `StandardScaler`, and `IsolationForest(random_state=42, n_estimators=150)`.

- CPU is calculated from process CPU-time deltas over a monotonic elapsed interval. One occupied logical core is 100%; multithreaded processes can exceed 100%. The first observation has a missing CPU rate.
- Disk rates use byte-counter deltas divided by elapsed seconds. The first observation, unavailable counter, counter reset or invalid interval produces a missing value, never a fabricated zero.
- Rate identity is **PID plus process creation time**, so PID reuse cannot produce a rate against another process's counters. Inaccessible/exited identities are removed from the rate cache.
- Required memory/thread/age measurements must be finite and nonnegative. Inaccessible, disappeared and zombie processes are safely skipped. Unsupported CPU/I/O fields remain nullable.
- Missing values remain SQL `NULL` and appear as missing in tables/CSV. Median imputation happens only inside the ML pipeline. A feature missing throughout training uses the imputer's zero fallback to preserve the six-column schema; this is a modeling fallback, not a claimed OS measurement.
- `IsolationForest.predict` yields `-1` (Anomalous) or `+1` (Normal). The stored score is `decision_function`: lower scores mean more unusual observations, with negative values anomalous.
- Before training, score, label and model version are `NULL`, and the UI displays **Not trained**.

SQLite contains the required `process_samples`, `models` and `settings` tables. `models` additionally stores an artifact SHA-256 checksum. Samples are indexed by UTC timestamp and `(pid, timestamp)`. SQL values are parameterized; writes use transactions and batches. WAL mode and separate short-lived connections allow concurrent collection and UI reads.

Default files:

```text
data/live.sqlite3
data/demo.sqlite3
data/live.collector.lock
data/demo.collector.lock
models/live/<version>.joblib
models/demo/<version>.joblib
```

These directories are ignored by Git. Set `ANOMALY_DATA_ROOT` before starting the server to keep them elsewhere, for example in a private directory on a local disk.

Settings defaults and allowed ranges:

| Setting | Default | Range |
| --- | --- | --- |
| Sampling interval | 5 seconds | 1–60 seconds |
| Contamination | 0.05 | 0.001–0.5 |
| Minimum training samples | 200 | 20–100,000 |
| Retention | 7 days | 1–30 days |

Retention runs on initialization, collection and settings changes. Training prunes expired observations before reading data. SQLite reuses freed pages; retention does not automatically shrink the physical file. For manual compaction, stop **all** app instances, back up the database, then use SQLite's `VACUUM` command.

Training uses up to the newest 50,000 retained observations (or the configured minimum when larger). This bounds memory use but favors recent behavior. History/anomaly tables and corresponding exports contain at most the newest 20,000 matching observations, explicitly disclosed in the UI. Overview counts and charts aggregate the full 24-hour window, independently of those table limits.

## Safety and limitations

- Monitoring never kills, suspends, modifies or injects into a process.
- It does not read command-line arguments, environment variables, file contents or private network payloads.
- Process names, PIDs and resource metrics are local operational data. Keep the data directory private. No remote database or cloud inference is used.
- Logs include operational events, counts and error types, not observed process names or command lines.
- Administrator privileges are not required. Permissions and OS support determine visibility and I/O availability.
- A global model mixes different process roles and repeated observations. A database server and an idle editor naturally differ; unusual does not mean malicious. Consider process-specific baselines as future work.
- The minimum row count is a technical gate, not evidence of a representative baseline. Multiple observations from one collection interval can satisfy it; collect representative behavior before relying on results.
- Summed RSS may double-count shared memory. Summed CPU is not normalized to the host's core count. Overview totals cover only visible processes, not an exact system-wide measurement.
- Process history groups by PID and can span reused PIDs; the chart explicitly states this. Rate calculations still use full process identity.
- Model artifacts are joblib files, which must be treated as executable trusted local data. The loader only accepts a registered version filename inside the configured model directory, verifies its checksum before deserializing the same bytes, and rejects arbitrary paths/uploads. Checksums do not defend against an attacker who can rewrite both the database and artifact. Never copy untrusted model files into this store.
- Keep the dependency environment consistent across saved model use. After changing scikit-learn versions, train a new model if loading fails.
- All versioned artifacts and metadata are retained for auditability; there is no model-version cleanup UI. Sample retention controls observations, not model artifacts.
- This is a local single-host educational MVP. There is no authentication, distributed collection, malware classification or automatic remediation. Do not expose its HTTP server publicly.
- Windows behavior is exercised locally. Linux-specific counter/locking paths still require validation on Linux.

## Tests and acceptance walkthrough

Local validation after the UI redesign: **56 tests passed**, the real Streamlit HTTP startup check passed, and desktop/mobile browser checks passed. See [VALIDATION.md](VALIDATION.md) for exact results, dependency versions, third-party warnings and environment limitations.

```bash
python -m pytest -q
python scripts/smoke_check.py
```

With the environment activated, `pytest -q` also works. Tests use temporary databases/model directories and do not train on or delete the user's existing data. They cover:

- rates, missing data, counter resets, first observations and PID reuse;
- inaccessible/exited/zombie processes and a real read-only psutil collection;
- configuration validation, retention, nullable round trips and concurrent SQLite writes;
- training minimums, deterministic predictions, six-column imputation, reload and artifact/path tampering;
- synthetic held-out evaluation, service retry, cross-process locking and clean start/stop;
- stress bounds and explicit opt-in, CSV safety, dashboard screens and the demo workflow.

The smoke checker launches a temporary Streamlit server on an available localhost port, checks HTTP health and the application page, then terminates only the server it created. AppTest separately executes actual application screens and interactions.

For an optional actual-browser check, use an installed Chrome/Edge browser and the Python `websockets` package:

```bash
python scripts/verify_dashboard.py
```

This checks horizontal navigation, rendered charts/globe, collection controls, and the mobile layout using temporary synthetic data. Screenshots and a report are saved under `artifacts/ui/`. The development runner here requires `--restricted-environment` to start its isolated headless browser; that option changes browser sandbox/GPU flags for local testing only. Normal application startup does not use it.

Manual acceptance:

1. Start with an empty data directory. Confirm **Not trained**, then Start and check populated real process rows.
2. Wait for representative history and at least 200 observations. Train and confirm metadata and scores on subsequent rows.
3. Filter processes/anomalies, select a process, inspect CPU/memory history and open an exported CSV.
4. Stop; confirm sample timestamps stop advancing. Start again; confirm one collector resumes.
5. Save new settings, restart the server and confirm persistence.
6. Run the demo walkthrough and confirm anomalous rows after training.

For project-report screenshots, use the demo so local process names are not exposed. Capture Overview with a chart, Processes with selected history, Anomalies with an inspected observation, Model metadata/evaluation, and Settings. Keep the **SYNTHETIC DEMO** banner visible. Save screenshots to a folder you choose; screenshots are not fabricated or supplied as proof of live accuracy.

## Troubleshooting

- **Not trained:** seed demo data or collect live observations, then explicitly train.
- **Insufficient samples:** collect more or adjust the minimum in Settings; do not confuse lowering this gate with improving accuracy.
- **Missing CPU/I/O:** allow another interval; unsupported or inaccessible counters remain missing.
- **Another app is collecting:** stop that server's collector or close that server. Do not delete an active lock file.
- **Model could not be verified/loaded:** use Train to create a new trusted model; do not bypass verification.
- **Port 8501 in use:** run `python -m streamlit run app.py --server.port 8502`.
- **Install fails in a restricted environment:** install requirements from an environment with PyPI access or an approved local wheel cache. During development here, outbound pip downloads were blocked; validation used existing installed scientific packages and a compatible locally cached psutil wheel in the project environment.

Implementation references: [Streamlit fragments](https://docs.streamlit.io/develop/api-reference/execution-flow/st.fragment) and [scikit-learn SimpleImputer](https://scikit-learn.org/stable/modules/generated/sklearn.impute.SimpleImputer.html).
