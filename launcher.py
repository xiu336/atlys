"""Start/reuse the local server; browser opening is a user's run.bat action."""
from __future__ import annotations
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import json
import webbrowser

root = Path(__file__).resolve().parent
port = int(os.getenv("BUYRIGHT_PORT", "8031"))
url = f"http://127.0.0.1:{port}"


def available():
    try:
        with urllib.request.urlopen(url + "/api/health", timeout=1) as response:
            return json.loads(response.read()).get("name") == "buyright"
    except (OSError, ValueError):
        return False


if available():
    webbrowser.open(url)
    print("已打开现有买对 Demo。")
else:
    process = subprocess.Popen([sys.executable, "-X", "utf8", str(root / "app.py")], cwd=root)
    for _ in range(50):
        if available():
            webbrowser.open(url)
            break
        if process.poll() is not None:
            raise SystemExit("服务未能启动，请检查终端错误或配置端口占用。")
        time.sleep(0.1)
    try:
        print("关闭此窗口或按 Ctrl+C 停止服务。")
        process.wait()
    except KeyboardInterrupt:
        process.terminate()
        process.wait(timeout=5)
