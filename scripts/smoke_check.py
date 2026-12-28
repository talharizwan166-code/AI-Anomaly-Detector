"""Check the actual Streamlit HTTP server, then stop only the server we launched."""
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request


def main():
    root = Path(__file__).resolve().parents[1]
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    with tempfile.TemporaryFile(mode="w+t", encoding="utf-8") as output:
        server = subprocess.Popen([
            sys.executable, "-m", "streamlit", "run", str(root / "app.py"),
            "--server.headless=true", "--server.address=127.0.0.1", f"--server.port={port}",
            "--browser.gatherUsageStats=false",
        ], cwd=root, stdout=output, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                if server.poll() is not None:
                    break
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=1) as response:
                        if response.status == 200:
                            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as page:
                                assert page.status == 200 and b"<html" in page.read().lower()
                            print("PASS: Streamlit health and application page returned HTTP 200.")
                            return
                except OSError:
                    time.sleep(0.2)
            output.seek(0)
            raise RuntimeError("Streamlit startup failed:\n" + output.read())
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=5)


if __name__ == "__main__":
    main()
