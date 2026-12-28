# Complete Design and Implementation Instructions for Codex CLI

**Project:** AI-Based Process Anomaly Detection and Operating System Resource Monitoring System  
**Application name:** Process Observatory  
**Stack:** Python, Streamlit, psutil, scikit-learn, SQLite  
**Delivery:** A working, tested local application with reproducible setup and documentation.

## 1. Instructions to paste into Codex

```text
Read CODEX_PROJECT_SPEC.md and CODEX_IMPLEMENTATION_GUIDE.md completely.
Inspect the current source files, applicable AGENTS.md instructions, README.md,
requirements.txt, tests, and VALIDATION.md before editing.

Implement and verify the complete AI-Based Process Anomaly Detection System
described in these documents. This repository already contains an implementation:
audit it against the requirements, preserve working behavior, and implement or
repair missing requirements incrementally. Do not replace working modules merely
to follow a different style. In a fresh repository, build the modules in the
implementation sequence in this guide.

First provide a short plan identifying the current state and any gaps. Then do
the implementation, run relevant tests, fix application errors, and verify the
actual Streamlit server starts. Continue through documentation and final
verification; do not stop after a proposal, scaffold, or mock dashboard.

Use real psutil measurements in live mode. Keep synthetic demo data and models
separate and visibly labeled. Never invent unavailable measurements, predictions,
test results, or evaluation scores. Preserve read-only process monitoring.

Keep the UI separate from collection, persistence, feature handling and ML.
Use explicit model training, versioned local artifacts, validated persistent
settings, configurable retention, and clean background start/stop with duplicate
collector protection. Never load arbitrary user-supplied model files.

Choose the simplest safe implementation for minor ambiguities and document the
decision. Preserve existing user data and model artifacts. Use temporary storage
for tests. Respect environment permissions; report inaccessible dependencies or
platform checks accurately instead of claiming they passed.

Update README.md with exact Windows/Linux setup, usage, demo, stress, testing,
architecture, limitations, and screenshot guidance. Update VALIDATION.md with
only results actually observed during this run.

Finish with completed features, exact test results, remaining limitations, and
the commands needed to run the application.
```

## 2. Scope and document roles

`CODEX_PROJECT_SPEC.md` is the original product brief. This guide supplies concrete design decisions, implementation steps and verification instructions. `README.md` is the operator guide. `VALIDATION.md` records observed results rather than promising future results.

The current repository already implements the MVP. Use the phases below as an audit and maintenance sequence when working here. Historical test counts and evaluation results must not be copied into a new validation report without rerunning the relevant checks.

The product lets a student or local operator observe OS process resource usage, collect history, train an unsupervised detector, and inspect unusual observations. An anomaly is **not a malware verdict**, probability of maliciousness, or causal diagnosis.

Keep the scope local and single-host. Authentication, remote agents, cloud inference, automated remediation, malware classification and process-specific models are outside the MVP.

## 3. Architecture and module boundaries

```mermaid
flowchart LR
    OS[OS processes] --> C[psutil collector]
    D[Labeled synthetic demo source] --> F[Validation and feature handling]
    C --> F
    F --> P[Current model inference or null predictions]
    P --> DB[(SQLite observations)]
    DB --> UI[Streamlit dashboard]
    DB --> T[Explicit background training]
    T --> A[Versioned local model artifact]
    A --> P
    UI --> S[Monitoring service]
    S --> C
    S --> D
```

Live and demo modes have separate databases, model directories, settings and collector locks.

| Module | Required responsibility |
| --- | --- |
| `app.py` | UI composition, navigation, filters, charts, exports, user actions |
| `src/config.py` | Validated settings, allowed modes, storage paths |
| `src/features.py` | Ordered feature schema, UTC helpers, numeric validation, counter rates |
| `src/collector.py` | Read-only psutil access, process identity, missing-field handling |
| `src/database.py` | SQLite schema, transactions, queries, settings, retention, metadata |
| `src/model.py` | Pipeline training, verified artifact loading, prediction, active version |
| `src/service.py` | Collector lifecycle, cross-process locking, background training, retries |
| `src/demo_data.py` | Deterministic synthetic generation and labeled evaluation |
| `src/presentation.py` | Human-readable statuses and spreadsheet-safe CSV |
| `src/stress.py` | Opt-in, bounded activity in the stress tool's own process |
| `scripts/smoke_check.py` | Actual HTTP startup check and cleanup of its own server |
| `tests/` | Unit, integration and Streamlit interaction tests |

Business logic must remain usable without a Streamlit session. Worker threads must not call Streamlit UI APIs. Use a resource-cached service per storage root and mode so ordinary reruns do not recreate collectors.

## 4. Data contract

### Process observations

Use a `process_samples` table with these fields:

| Field | Storage / meaning |
| --- | --- |
| `id` | Integer primary key |
| `collected_at_utc` | Non-null, consistently formatted timezone-aware UTC ISO timestamp |
| `pid` | Non-null integer process ID |
| `process_name` | Non-null process name |
| `cpu_percent` | Nullable real, percent of one logical core |
| `memory_rss_mb` | Non-null real, RSS bytes divided by 1024 squared |
| `thread_count` | Non-null integer thread count |
| `process_age_seconds` | Non-null real process age |
| `disk_read_bps` | Nullable real bytes read per second |
| `disk_write_bps` | Nullable real bytes written per second |
| `anomaly_score` | Nullable real `decision_function` output |
| `anomaly_label` | Nullable integer, constrained to -1 or +1 when present |
| `model_version` | Nullable identifier of the model that scored this observation |

Index `collected_at_utc` and `(pid, collected_at_utc)`. Apply parameterized SQL to all values, including filters. Batch inserts must commit transactionally. Use WAL and short-lived connections so collection and UI reads can coexist.

### Models and settings

The `models` table must contain:

```text
model_version        unique primary key
trained_at_utc       UTC training completion timestamp
training_rows        number of valid rows actually used
feature_names_json   ordered feature names
contamination        threshold parameter used for that training
artifact_path        registered local artifact filename
artifact_sha256      checksum verified before deserialization
```

The `settings` table contains `key` and `value`, with a unique primary key on `key`. Serialize settings safely, validate them before writing, and fall back to documented defaults for malformed stored values.

| Setting | Default | Allowed range |
| --- | --- | --- |
| Sampling interval | 5 seconds | 1 to 60 seconds |
| Contamination | 0.05 | 0.001 to 0.5 |
| Minimum training observations | 200 | 20 to 100,000 integers |
| Retention | 7 days | 1 to 30 whole days |

When modifying an existing schema, preserve stored observations and model metadata. Do not delete databases to resolve migration issues.

## 5. Collection and feature engineering

For each sampling pass:

1. Assign a shared UTC collection timestamp to the batch.
2. Enumerate processes using psutil.
3. Read only PID, name, creation time, CPU counters, RSS, thread count and supported disk counters.
4. Use `(pid, creation_time)` as the identity in the previous-counter cache.
5. Measure elapsed time with a monotonic clock.
6. Compute valid rates, validate required fields, and skip invalid/inaccessible observations.
7. Replace the previous-counter cache with the current valid identities, removing exited processes.
8. Score through the active model if one exists, then persist the batch and apply retention.

Rate equations:

```text
CPU % = 100 * delta(user_cpu_seconds + system_cpu_seconds) / elapsed_seconds
read bytes/s = delta(read_bytes) / elapsed_seconds
write bytes/s = delta(write_bytes) / elapsed_seconds
```

First observations, unavailable counters, nonpositive elapsed time and counter resets produce missing rates. A genuine unchanged counter over a valid interval produces zero. Never replace missing measurements with fabricated zero in storage or display.

Use the exact ordered numeric features:

```python
FEATURE_NAMES = [
    "cpu_percent",
    "memory_rss_mb",
    "thread_count",
    "process_age_seconds",
    "disk_read_bps",
    "disk_write_bps",
]
```

Do not train on PID, name, timestamp, previous predictions or synthetic truth labels. Reject invalid required measurements. Convert invalid optional numeric values to missing before ML preprocessing.

Catch `NoSuchProcess`, `AccessDenied`, `ZombieProcess`, unsupported metric APIs and appropriate OS errors. Required-field failures skip the process; optional counter failures leave that field missing. Do not require administrator privileges.

## 6. Collector lifecycle and responsiveness

Collection starts only after **Start**. The default opening state is stopped. Repeated Start clicks must be idempotent.

Use both an in-process lifecycle guard and an OS file lock for each mode's data store. A second browser session must reuse the existing service; a second app process must receive a clear message if it cannot acquire the collector lock.

Use an interruptible event wait between sampling passes. **Stop** requests shutdown, waits for the current pass within a bounded timeout, and keeps the lock held until the worker actually finishes. Release locks in a `finally` block; OS process exit must also release the lock.

Keep sampling failures visible and retry recoverable failures on later cycles. Log error categories rather than process details. Closing a browser is not equivalent to stopping the server or collector; explain this in the UI.

Run model training in a separate worker. Allow monitoring to continue with the previous active model while training. Prevent duplicate training jobs in one service. Expose training progress as a truthful state such as "Training", without invented percentages.

The existing UI refresh interval is 3 seconds, separate from the configurable collection interval. Query only necessary data and avoid constructing an entire multi-day dataset for every rerun.

## 7. Machine-learning implementation

Build this pipeline:

```python
Pipeline([
    ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
    ("scaler", StandardScaler()),
    ("detector", IsolationForest(
        n_estimators=150,
        contamination=settings.contamination,
        random_state=42,
        n_jobs=1,
    )),
])
```

Require the configured minimum of valid training observations, default 200. Show a message containing the required and available counts when insufficient. Use retained historical rows, capped at the newest `max(50_000, min_training_samples)` observations to bound memory.

Fit preprocessing on training data only. Keep the six-feature schema even if a counter is missing throughout training. The imputer's all-missing-column fallback belongs inside the model; raw data remains missing. Explain this limitation.

Save each successful training run under a new version:

1. Fit a new pipeline without mutating the active pipeline.
2. Write a temporary artifact inside the trusted model directory.
3. Atomically rename it to its versioned filename.
4. Calculate the checksum and commit matching SQLite metadata.
5. Activate the new model only after persistence succeeds.
6. On failure, retain the previous model and remove only incomplete files created by that run.

Loading must restrict filenames to registered versions within the configured model directory. Reject path traversal and symlink escapes. Verify the checksum and deserialize the exact verified bytes. Validate the feature schema and pipeline structure. A failed load must leave monitoring available and permit retraining.

Joblib artifacts are trusted local executable data. A checksum does not protect against someone who can replace both the artifact and its database registration. Do not add arbitrary uploads or model-path inputs.

For subsequent observations, store:

```text
pipeline.predict(...)            -1 = Anomalous, +1 = Normal
pipeline.decision_function(...)  lower = more unusual
active model version             which model produced this result
```

Before training, all three prediction fields are null and the UI says **Not trained**. Retraining must not silently rewrite historical predictions. Never present decision scores as probabilities.

## 8. Dashboard design

Use a wide Streamlit layout, a persistent sidebar and clear typography. Preserve native accessible labels and keyboard interactions. Tables may scroll horizontally; avoid fixed-width layouts that cut off controls on smaller screens.

Existing theme tokens:

| Purpose | Value |
| --- | --- |
| Primary / CPU chart | `#0D9488` |
| Page background | `#F8FAFC` |
| Secondary background | `#E8EEF4` |
| Text | `#14263D` |
| Memory chart | `#6366F1` |

Keep text labels alongside status colors. Use neutral language such as "Anomalous" and "Unusual observation"; avoid alarming malware claims. Missing metrics should display as missing or a dash.

The sidebar contains:

- **Live system / Synthetic demo** data source.
- **Overview / Processes / Anomalies / Model / Settings** navigation.
- **Start / Stop** collection controls.
- UTC and shared-session behavior notes.
- A brief seed, train, start walkthrough in demo mode.

Every screen must show collection/model status. Demo mode must display a prominent **SYNTHETIC DEMO** banner. Empty, untrained, loading, insufficient-data and error states require useful instructions.

### Overview

Show latest batch time, observed process count, summed process CPU, summed RSS, and recent anomalies. Show 24-hour observation, scored-observation and anomaly counts.

Calculate anomaly rate as `anomalous / scored`, excluding untrained rows. If no rows are scored, show unavailable rather than 0%.

Chart CPU and RSS over the full last 24 hours. Aggregate per-batch totals first and then average those totals by minute. Disclose that CPU may exceed 100%, inaccessible processes are absent, and summed RSS may count shared memory more than once.

### Processes

Display the latest batch as a sortable table with all required metrics, prediction status, score and model version. Support a literal, case-insensitive name filter and status filter.

Provide selected-process CPU/memory history for the last 24 hours and CSV export. Keep selection ordering stable as CPU values change. The existing history query groups by PID; state clearly that reused PIDs can span process lifetimes.

### Anomalies

Query anomalous rows within the last 24 hours, with a process-name filter. Show time, PID, name, score, features and model version. Let the user inspect an observation's measured values.

Explain observations using their actual metrics. Optional comparisons with training medians must identify the model used and must not imply causation.

### Model

Show dataset size, minimum required count, contamination control, explicit Train button, training/error state and active model metadata. Disable duplicate training submission while training is active.

In demo mode, provide baseline seeding and held-out synthetic evaluation. In live mode, explain that precision/recall/F1 is unavailable without ground-truth labels.

### Settings

Provide validated sampling interval, retention and minimum training count controls. Persist changes and confirm success. Explain metric permissions, lifecycle behavior and model trust.

Changing retention may remove expired observations immediately; label this behavior. Describe the separate stress command and its bounds.

### Export behavior

Export the actual filtered observations with units conveyed through column names. Use UTF-8 CSV and escape string cells that could be interpreted as spreadsheet formulas.

The existing history/anomaly table and export limit is 20,000 newest matching rows. Disclose that limit. Full-window summary counts must not be computed from the truncated table.

## 9. Synthetic demo and controlled stress

Keep demo artifacts under `data/demo.sqlite3` and `models/demo/`; live artifacts use `data/live.sqlite3` and `models/live/`.

Provide deterministic generation with fixed random seeds. Use a fixed default timestamp for repeatable generator tests and explicit current timestamps when seeding the dashboard's recent history.

The default walkthrough seeds 600 synthetic baseline observations, trains on the baseline, and then generates subsequent batches containing injected high-resource anomalies. At least one injected observation must be predicted anomalous after default demo training.

Evaluate a separate seeded dataset containing both baseline examples and labeled injected anomalies. Compute precision, recall and F1 from actual predictions with the anomaly class treated as positive. Keep truth labels out of model inputs. State that synthetic evaluation is not proof of live accuracy.

The stress tool must:

- Require `--confirm`.
- Accept a duration from 1 to 60 seconds.
- Allocate at most 256 MB in its own process.
- Use at most one busy Python thread for CPU activity.
- Support Ctrl+C and automatic expiration.
- Release its own resources on exit.
- Never terminate, suspend or change another monitored process.

Stress creates actual activity; it must not promise that the trained model will flag it.

## 10. Security, storage and failure behavior

Bind the dashboard to localhost by default and disable Streamlit usage telemetry. Do not add external analytics, cloud APIs or outbound data submission.

The collector must not read process command lines, environments, file contents, private network payloads or credentials. Use Python logging for operational state and sanitized failures.

Validate settings before saving. Use only allowed mode names for storage paths. Keep generated data, model artifacts, environments, caches and logs out of version control.

Prune expired observations at service initialization, during collection, before training and when retention changes. SQLite may reuse freed space without shrinking its file; document the distinction. Retention limits observation age, not absolute disk size.

Handle these user-visible states:

| Condition | Required behavior |
| --- | --- |
| No observations | Clear Start instruction; no fabricated charts |
| No trained model | Continue collection; null predictions; Not trained |
| Too few valid training rows | Show required and available counts |
| Inaccessible/exited process | Skip safely; preserve the rest of the batch |
| Unsupported optional counter | Missing metric; continue monitoring |
| Duplicate collector | Keep one collector; show explanatory status |
| Sampling/storage failure | Sanitized error and retry behavior; no false success |
| Invalid saved settings | Use validated defaults for invalid values |
| Invalid model artifact | Refuse loading; allow monitoring and retraining |
| Empty filter result | Explain no matches; do not show unrelated rows |

## 11. Step-by-step implementation sequence

| Phase | Work | Completion evidence |
| --- | --- | --- |
| 1. Inspect | Read specifications and code; inventory environment; identify gaps | Short plan grounded in actual files |
| 2. Foundation | Settings, paths, feature schema, SQLite repository | Validation, nullable persistence, retention and filter tests |
| 3. Collection | psutil sampling, rates, identity cache, lifecycle/locks | Real observations plus mocked exit/denial/reuse tests |
| 4. ML | Pipeline, sample gate, artifact persistence/loading, inference | Deterministic train/reload tests and pre-training nulls |
| 5. Demonstration | Separate synthetic generator/evaluation and bounded stress | Reproducible anomalies; opt-in and bounds verified |
| 6. UI | Five screens, meaningful states, charts, filters, exports | AppTest navigation and interaction coverage |
| 7. Integration | Live collection through inference; concurrency and error handling | Stored live predictions; no duplicate workers |
| 8. Delivery | README, validation record, run commands, startup check | Passing applicable tests and real HTTP startup |

Implement small coherent changes and test the affected behavior before moving on. When a failure appears, determine whether the application, test expectation, dependency compatibility or environment caused it; fix the actual cause.

Do not change detector labels, inject predictions or weaken tests merely to produce a green report. Do not repeat a broad test suite after documentation-only edits unless there is a specific reason.

## 12. Test plan

Use temporary directories for databases and artifacts. Do not delete or train on a user's existing live store during automated testing.

Required test categories:

1. **Features:** ordering, exclusions, missing values, NaN/infinity, negative values, first sample, valid zero delta, reset and invalid elapsed time.
2. **Collector:** inaccessible/disappeared/zombie processes, unavailable counters, PID reuse, bounded cache, real read-only sampling.
3. **Database:** nullable round trips, parameterized filters, transactional batches, settings persistence/fallback, retention, concurrent access, full-window aggregation.
4. **Model:** insufficient samples, untrained nulls, ordered pipeline, all-missing features, deterministic predictions, correct label/score semantics, saved-model equivalence, corrupt artifact and path rejection.
5. **Service:** idempotent start, bounded stop, restart, second-process lock contention, retry after a transient failure, background training, live/demo isolation.
6. **Demo:** deterministic data, held-out labels, actual calculated metrics, default post-training anomalies.
7. **Stress and export:** required opt-in, bounds, small bounded execution, CSV formula escaping, correct displayed statuses.
8. **UI:** all empty screens, demo seed/train/start workflow, populated charts/tables, settings and evaluation states.
9. **Integration:** real psutil samples persisted, default training gate satisfied, and subsequent observations scored with the trained version.
10. **Startup:** actual Streamlit HTTP health and application document return success, followed by cleanup of only the server created by the check.

HTTP startup alone does not prove UI interactions work. AppTest alone does not prove a real HTTP server starts. Exercise both and report their scopes.

## 13. Run and verification commands

After creating and activating a virtual environment:

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python scripts/smoke_check.py
python -m streamlit run app.py
```

Use `pytest -q` as an equivalent test command when the environment is activated.

On this Windows workspace, use the prepared environment directly if the system Python launcher is unavailable:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/smoke_check.py
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Optional demonstration commands:

```bash
python -m src.demo_data --evaluate
python -m src.stress --confirm --cpu --memory-mb 64 --seconds 10
```

Run demo commands in an explicitly chosen demo storage root when validating, and run stress only when deliberately testing real resource activity.

If dependency downloads are blocked, inspect available local dependencies or approved wheel caches. Document the environment used. Do not describe successful checks against installed packages as a verified fresh online installation.

## 14. Acceptance checklist and final delivery

- [ ] The documented launch command starts the application.
- [ ] A fresh data store works without a model and displays Not trained.
- [ ] Live rows contain real measurements and explicit missing values.
- [ ] Start/Stop works without duplicate collectors.
- [ ] Access denial, process exit and unavailable metrics do not crash collection.
- [ ] Default training requires at least 200 valid observations.
- [ ] Training saves versioned metadata/artifacts and subsequent samples receive real predictions.
- [ ] Tables, filters, 24-hour history, charts and CSV operate on persisted observations.
- [ ] Sampling, contamination and retention settings persist with the documented save behavior.
- [ ] Retention removes expired observations.
- [ ] Demo data/models remain isolated and visibly labeled.
- [ ] Default demo training produces anomalous subsequent observations.
- [ ] Synthetic evaluation uses held-out labels and reports computed metrics.
- [ ] Stress is explicitly opted in, bounded and stoppable.
- [ ] Model loading rejects arbitrary paths and unverifiable artifacts.
- [ ] Applicable tests pass, and unverified platforms are identified.
- [ ] README includes setup, architecture, workflows, limitations and screenshot guidance.
- [ ] VALIDATION records actual commands, results, warnings and environmental limits.

For screenshots, use demo mode and keep its banner visible. Capture the overview, process history, anomalous observation details, model metadata/evaluation and settings. Do not fabricate screenshots or present synthetic screenshots as live accuracy evidence.

The final response should briefly state what was implemented or repaired, what was tested, remaining limitations, and the exact launch command. Link to README and validation evidence.
