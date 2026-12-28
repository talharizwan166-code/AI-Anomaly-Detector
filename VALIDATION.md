# Local validation record

Validated on Windows with Python 3.14.6 on 2026-10-20. Updated after the black-and-purple dashboard redesign.

## Automated tests

Command:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Result: **56 passed in 31.89 seconds**.

Coverage includes real psutil collection, real live collection → persisted samples → training with the default 200-row minimum → subsequent inference, inaccessible/disappearing processes, PID reuse, counter resets, missing metrics, SQLite retention/settings/concurrency, artifact verification, cross-process collector locking, bounded stress, and Streamlit interactions across all five screens.

The run reported 1,810 instances of a third-party `DeprecationWarning`: joblib 1.5.3 assigns an array shape while deserializing, which NumPy 2.5 deprecates. The warnings arise from model reloads in model and UI tests; those tests passed. Warnings remain visible rather than being suppressed.

The redesigned UI tests cover horizontal navigation, all five empty screens, demo seeding/training/evaluation, process-name filtering, no-match states, anomaly-only results, CSV controls, settings persistence, and escaping process names before inserting them into HTML.

An existing retry test had a timing race: it observed a committed database batch before the worker published its recovered status. The test now waits for the completed recovery state. Collection, persistence and ML implementation files were not changed by the redesign.

## Actual HTTP startup

Command:

```powershell
.\.venv\Scripts\python.exe scripts/smoke_check.py
```

Result: **PASS**. A real `python -m streamlit run app.py` subprocess returned HTTP 200 from both `/_stcore/health` and `/`. The checker then stopped the subprocess it launched.

The HTTP smoke check verifies startup and the frontend document. Streamlit AppTest separately verifies execution of the Python dashboard, navigation, seeding, training, predicted tables, and evaluation.

## Redesigned dashboard: actual browser checks

Command used in this restricted Windows runner:

```powershell
.\.venv\Scripts\python.exe scripts/verify_dashboard.py --restricted-environment --browser "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
```

Result: **PASS** across all five screens at a 1440 x 1400 desktop viewport and a 390 x 844 mobile viewport. The browser test used a temporary demo database/model store and a separate temporary browser profile.

Verified:

- The untrained empty dashboard loads with the new theme.
- Synthetic mode remains visibly labeled.
- CPU/memory charts render actual stored demo observations.
- The locally rendered purple globe canvas loads.
- Start creates new stored samples, and the application's Stop control stops collection.
- Overview, Processes, Anomalies, Model and Settings render without Streamlit exceptions.
- The mobile layout has no horizontal page/content overflow.
- No JavaScript exceptions were captured during the successful run.

The final browser pass used Edge. Chrome also completed an earlier browser pass, but repeated headless Chrome starts were inconsistent in this restricted runner. The test waits for lazy-loaded widgets and completed page rendering, and scopes Start/Stop to application controls rather than Streamlit's own script toolbar.

Generated evidence:

- [Desktop dashboard](artifacts/ui/dashboard-desktop.png)
- [Mobile dashboard](artifacts/ui/dashboard-mobile.png)
- [Process monitoring](artifacts/ui/processes-desktop.png)
- [Anomaly alerts](artifacts/ui/anomalies-desktop.png)
- [Model screen](artifacts/ui/model-desktop.png)
- [Settings screen](artifacts/ui/settings-desktop.png)
- [Machine-readable browser result](artifacts/ui/report.json)

Screenshots were inspected visually. They show synthetic data and do not establish real-world detection accuracy. Generated browser artifacts are ignored by Git. Streamlit 1.66 also logs deprecation notices for the older `use_container_width` argument, retained for compatibility with the supported dependency range; rendering tests pass.

## Demo CLI

`python -m src.demo_data --evaluate` completed successfully in an isolated temporary data directory. It trained on 600 synthetic baseline observations and created only the demo database, not the live database.

Held-out seeded synthetic evaluation:

| Measurement | Observed result |
| --- | --- |
| Evaluation observations | 400 |
| Injected anomalies | 60 |
| Predicted anomalies | 84 |
| Precision | 0.7142857142857143 |
| Recall | 1.0 |
| F1 | 0.8333333333333334 |

These are computed results on generated labels, **not evidence of real-world accuracy**. All 60 injected anomalies were detected, along with 24 synthetic baseline observations flagged as anomalous.

## Dependency and syntax checks

`python -m pip install --no-index -r requirements.txt` confirmed all required dependencies are satisfied in the prepared environment. `python -m compileall -q app.py src scripts` completed without errors.

Primary versions used:

| Package | Version |
| --- | --- |
| Streamlit | 1.66.0 |
| psutil | 7.2.2 |
| NumPy | 2.5.3 |
| pandas | 3.0.3 |
| scikit-learn | 1.9.0 |
| joblib | 1.5.3 |
| pytest | 9.1.1 |

## Environment limitations

- The machine's `python` Microsoft Store alias and `py` launcher did not work. Validation used the installed Python interpreter and the project's `.venv\Scripts\python.exe`.
- Outbound PyPI access was blocked by the execution environment. The project virtual environment uses installed system scientific packages and a compatible cached psutil package. An entirely fresh online dependency installation was not verified.
- Linux-specific behavior was implemented but not executed on a Linux host.
- No long-duration soak test or large multi-day database benchmark was performed. Training and UI table limits bound their in-memory datasets; retention bounds stored observation age.
- The model is global, and false positives are expected. Real observations have no ground-truth labels, so no real-world precision/recall/F1 is claimed.
