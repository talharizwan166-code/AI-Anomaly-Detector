"""Optional real-browser UI check using installed Chrome/Edge and websockets.

Uses temporary demo storage and a temporary browser profile. Saves screenshots,
checks navigation/refresh/responsive layout, and closes only its own processes.
Run: python scripts/verify_dashboard.py
"""
import argparse
import base64
from datetime import timedelta
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def read_json(url):
    with urllib.request.urlopen(url, timeout=2) as response:
        return json.loads(response.read())


class Browser:
    def __init__(self, connection):
        self.connection = connection
        self.sequence = 0
        self.errors = []

    def call(self, method, **params):
        self.sequence += 1
        number = self.sequence
        self.connection.send(json.dumps({"id": number, "method": method, "params": params}))
        while True:
            message = json.loads(self.connection.recv(timeout=30))
            if message.get("method") == "Runtime.exceptionThrown":
                self.errors.append(message["params"])
            if message.get("id") == number:
                if "error" in message:
                    raise RuntimeError(message["error"])
                return message.get("result", {})

    def evaluate(self, expression):
        result = self.call("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in result:
            raise RuntimeError(result["exceptionDetails"])
        return result.get("result", {}).get("value")

    def wait(self, expression, timeout=60):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.evaluate(f"Boolean(document.body) && ({expression})"):
                return
            time.sleep(.2)
        diagnostic = self.evaluate("document.body?.innerText.slice(0,1200)")
        raise AssertionError(f"Browser condition timed out: {expression}\nVisible text: {diagnostic}")

    def click_label(self, label):
        self.wait("Array.from(document.querySelectorAll('label')).some(el => "
                  f"el.textContent.trim() === {json.dumps(label)})")
        self.evaluate(
            "Array.from(document.querySelectorAll('label')).find(el => "
            f"el.textContent.trim() === {json.dumps(label)}).click()"
        )

    def click_button(self, label):
        # Streamlit's own toolbar also has a "Stop" button while a script runs.
        # Scope monitoring controls to their stable application widget keys.
        if label in {"Start", "Stop"}:
            target = ("Array.from(document.querySelectorAll('.st-key-controls button')).find(el=>"
                      f"el.textContent.trim() === {json.dumps(label)})")
            self.wait(f"Boolean({target})")
            self.evaluate(f"({target}).click()")
            return
        self.wait("Array.from(document.querySelectorAll('button')).some(el => "
                  f"el.textContent.trim() === {json.dumps(label)})")
        self.evaluate(
            "Array.from(document.querySelectorAll('button')).find(el => "
            f"el.textContent.trim() === {json.dumps(label)}).click()"
        )

    def screenshot(self, path):
        image = self.call("Page.captureScreenshot", format="png", captureBeyondViewport=False)
        path.write_bytes(base64.b64decode(image["data"]))


def main():
    from websockets.sync.client import connect
    from websockets.exceptions import ConnectionClosed
    from src.config import Settings
    from src.demo_data import generate_demo
    from src.features import utc_now
    from src.service import MonitoringService

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts" / "ui")
    parser.add_argument("--restricted-environment", action="store_true",
                        help="Use headless-browser compatibility flags in a restricted test runner.")
    args = parser.parse_args()
    candidates = [
        args.browser,
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        *[Path(path) for name in ("chromium", "chromium-browser", "google-chrome") if (path := shutil.which(name))],
    ]
    executable = next((path for path in candidates if path and path.is_file()), None)
    if executable is None:
        parser.error("Install Chrome/Edge or pass --browser with an existing executable.")
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "report.json").unlink(missing_ok=True)
    app_port, browser_port = free_port(), free_port()
    processes = []
    with tempfile.TemporaryDirectory(prefix="observatory-browser-") as temporary:
        temporary = Path(temporary)
        service = MonitoringService(temporary, "demo")
        service.seed_demo()
        service.model.train(service.repository.samples(), Settings())
        rows, _ = generate_demo(200, seed=99, anomaly_fraction=.15, start=utc_now() - timedelta(seconds=50))
        service.repository.insert_samples(service.model.predict(rows))
        with (args.output / "server.log").open("w", encoding="utf-8") as output:
            try:
                processes.append(subprocess.Popen([
                    sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py"),
                    "--server.headless=true", f"--server.port={app_port}", "--server.address=127.0.0.1",
                ], cwd=ROOT, env=dict(os.environ, ANOMALY_DATA_ROOT=str(temporary)), stdout=output, stderr=subprocess.STDOUT))
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    try:
                        with urllib.request.urlopen(f"http://127.0.0.1:{app_port}/_stcore/health", timeout=1):
                            break
                    except OSError:
                        time.sleep(.2)
                processes.append(subprocess.Popen([
                    str(executable), "--headless=new", "--disable-gpu", "--no-first-run",
                    *(["--in-process-gpu", "--disable-gpu-sandbox", "--no-sandbox"] if args.restricted_environment else []),
                    "--no-default-browser-check", "--disable-background-networking", "--disable-extensions",
                    f"--user-data-dir={temporary / 'browser'}", f"--remote-debugging-port={browser_port}",
                    "--window-size=1440,1400", "about:blank",
                ], stdout=output, stderr=subprocess.STDOUT))
                deadline = time.monotonic() + 30
                target = None
                while time.monotonic() < deadline:
                    try:
                        target = next(item for item in read_json(f"http://127.0.0.1:{browser_port}/json") if item["type"] == "page")
                        break
                    except (OSError, StopIteration):
                        time.sleep(.2)
                assert target, "Browser debugging endpoint was not available."
                with connect(target["webSocketDebuggerUrl"], max_size=15_000_000) as connection:
                    browser = Browser(connection)
                    browser.call("Runtime.enable")
                    browser.call("Page.enable")
                    browser.call("Emulation.setDeviceMetricsOverride", width=1440, height=1400, deviceScaleFactor=1, mobile=False)
                    browser.call("Page.navigate", url=f"http://127.0.0.1:{app_port}")
                    browser.wait("document.body.innerText.includes('Dashboard overview')")
                    browser.wait("Array.from(document.querySelectorAll('label')).some(el => el.textContent.trim() === 'Synthetic demo')")
                    browser.wait("document.querySelector('iframe')?.contentDocument?.querySelector('canvas')?.width > 0")
                    print("Browser: empty dashboard loaded.", flush=True)
                    browser.screenshot(args.output / "dashboard-empty.png")
                    browser.click_label("Synthetic demo")
                    browser.wait("document.body.innerText.includes('SYNTHETIC DEMO')")
                    time.sleep(2)
                    browser.screenshot(args.output / "dashboard-desktop.png")
                    charts = browser.evaluate("Array.from(document.querySelectorAll('[data-testid]')).filter(el=>/vega/i.test(el.dataset.testid)).map(el=>({id:el.dataset.testid,html:el.outerHTML.slice(0,1500)}))")
                    (args.output / "chart-dom.json").write_text(json.dumps(charts, indent=2), encoding="utf-8")
                    browser.wait("document.querySelectorAll('[data-testid=\"stVegaLiteChart\"] canvas, [data-testid=\"stVegaLiteChart\"] svg, .vega-embed canvas, .vega-embed svg').length >= 2")
                    browser.wait("document.querySelector('iframe')?.contentDocument?.querySelector('canvas')?.width > 0")
                    time.sleep(1)
                    browser.screenshot(args.output / "dashboard-desktop.png")
                    print("Browser: demo charts and animated globe rendered.", flush=True)
                    # Automatic refresh must reflect actual newly collected observations.
                    browser.click_button("Start")
                    browser.wait("document.body.innerText.includes('Collecting')")
                    first = service.repository.count_samples()
                    deadline = time.monotonic() + 15
                    while time.monotonic() < deadline and service.repository.count_samples() <= first:
                        time.sleep(.2)
                    assert service.repository.count_samples() > first
                    browser.click_button("Stop")
                    browser.wait("document.body.innerText.includes('Stopped')")
                    print("Browser: Start/Stop and new stored samples verified.", flush=True)
                    for page, title in (
                        ("Processes", "Process monitoring"), ("Anomalies", "Anomaly alerts"),
                        ("Model", "Detection intelligence"), ("Settings", "Workspace settings"),
                    ):
                        browser.click_label(page)
                        browser.wait(f"document.querySelector('h1')?.textContent === {json.dumps(title)}")
                        required_button = {
                            "Processes": "Export visible processes", "Anomalies": "Export matching anomalies",
                            "Model": "Train model", "Settings": "Save settings",
                        }[page]
                        browser.wait("Array.from(document.querySelectorAll('button')).some(el=>"
                                     f"el.textContent.trim() === {json.dumps(required_button)})")
                        if page == "Processes":
                            browser.wait("document.querySelector('.st-key-panel-process-history-cpu_percent canvas, .st-key-panel-process-history-cpu_percent svg') !== null")
                        browser.wait("!document.querySelector('[data-testid=\"stSkeleton\"]')")
                        browser.wait("!document.querySelector('[data-stale=\"true\"]') && !document.querySelector('.stApp[data-test-script-state=\"running\"]')")
                        time.sleep(.5)
                        assert not browser.evaluate("!!document.querySelector('[data-testid=\"stException\"]')")
                        browser.screenshot(args.output / f"{page.lower()}-desktop.png")
                    browser.click_label("Overview")
                    browser.wait("document.querySelector('h1')?.textContent === 'Dashboard overview'")
                    browser.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
                    browser.call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True)
                    time.sleep(1)
                    browser.screenshot(args.output / "dashboard-mobile.png")
                    assert browser.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "Mobile page overflows horizontally"
                    # Compare actual element extents as Streamlit scrolls inside its app view.
                    assert browser.evaluate("document.querySelector('.stMainBlockContainer').scrollWidth <= window.innerWidth"), "Dashboard content overflows"
                    assert not browser.errors, browser.errors
                    report = {"status": "PASS", "screens": 5, "desktop": "1440x1400", "mobile": "390x844",
                              "background_collection": True, "data_source": "synthetic demo", "javascript_errors": browser.errors,
                              "screenshots": str(args.output)}
                    (args.output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
                    print(json.dumps(report, indent=2))
                    # Graceful browser shutdown closes renderer/cache processes
                    # before TemporaryDirectory removes the isolated profile.
                    try:
                        browser.call("Browser.close")
                    except ConnectionClosed:
                        pass
                    processes[-1].wait(timeout=15)
            finally:
                for process in reversed(processes):
                    if process.poll() is None:
                        process.terminate()
                        try:
                            process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait(timeout=5)


if __name__ == "__main__":
    main()
