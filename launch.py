"""Windows convenience launcher. Starts the local demo and opens Chrome."""
import os
import subprocess
import webbrowser
from pathlib import Path
from urllib.request import urlopen
import json

os.environ.pop("TRIP_TABLE", None)
from app import Local, ThreadingHTTPServer

url = "http://127.0.0.1:8734/"
def open_page():
    for folder in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if folder not in os.environ:
            continue
        chrome = Path(os.environ[folder]) / "Google/Chrome/Application/chrome.exe"
        if chrome.is_file():
            subprocess.Popen([str(chrome),url])
            return
    webbrowser.open(url)

if __name__ == "__main__":
    try:
        server = ThreadingHTTPServer(("127.0.0.1",8734),Local)
    except OSError:
        with urlopen(url+"trip",timeout=3) as response:
            d = json.load(response)
        if d["stops"][3]["en"] != "Model Town" or "Powertools" not in d["engine"]:
            raise
        open_page()
    else:
        print("FogStop is running at",url,"  Press Ctrl+C to stop.")
        open_page()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            server.server_close()
