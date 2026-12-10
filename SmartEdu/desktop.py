"""SmartEdu desktop application.

Starts the same local SmartEdu server (server.py) in a background thread and shows the
interface in its own window (pywebview → Microsoft Edge WebView2 on Windows), without a
browser address bar. Data is shared with SmartEdu.cmd: %LOCALAPPDATA%\\SmartEdu\\course.sqlite.

Run from source:  py -3 desktop.py
Build the .exe:   see build-exe.cmd or .github/workflows/build-desktop.yml
"""
import json
import os
import socket
import sys
import threading
import urllib.request
from pathlib import Path

APP_TITLE = 'SmartEdu'
PREFERRED_PORT = 8764


def app_dir():
    """Folder of SmartEdu.exe (or of this file when run from source)."""
    return Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent


def load_env_next_to_app():
    """Read .env placed next to SmartEdu.exe (OpenRouter key, SMTP settings).
    server.py reads .env from its own folder, which is a temporary folder inside the .exe."""
    for env in (app_dir() / '.env', app_dir() / 'SmartEdu' / '.env'):
        if not env.is_file():
            continue
        for line in env.read_text('utf-8-sig').splitlines():
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                key, value = key.strip(), value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
        break


def running_smartedu(port):
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/status', timeout=1.5) as r:
            return 'role' in json.load(r)
    except (OSError, ValueError):
        return False


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def start_server():
    """Return (url, server or None). Reuses a SmartEdu that is already running on 8764."""
    import server
    server.init()
    for port in (PREFERRED_PORT, None):
        port = port or free_port()
        try:
            httpd = server.SmartEduServer(('127.0.0.1', port), server.Handler)
        except OSError:
            if port == PREFERRED_PORT and running_smartedu(port):
                return f'http://127.0.0.1:{port}/', None
            continue
        threading.Thread(target=httpd.serve_forever, daemon=True, name='smartedu-server').start()
        return f'http://127.0.0.1:{port}/', httpd
    raise RuntimeError('SmartEdu серверін іске қосу мүмкін болмады.')


def show_error(text):
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, APP_TITLE, 0x10)
    else:
        print(text, file=sys.stderr)


def attach_log():
    """The windowed .exe has no console: send print() output (e.g. password reset codes
    when e-mail is not configured) to %LOCALAPPDATA%\\SmartEdu\\smartedu.log."""
    if not getattr(sys, 'frozen', False) and sys.stdout is not None:
        return
    folder = Path(os.environ.get('SMARTEDU_DATA') or Path(os.environ.get('LOCALAPPDATA', app_dir())) / 'SmartEdu')
    try:
        folder.mkdir(parents=True, exist_ok=True)
        stream = open(folder / 'smartedu.log', 'a', encoding='utf-8', buffering=1)
        sys.stdout = sys.stderr = stream
    except OSError:
        pass


def main():
    attach_log()
    load_env_next_to_app()
    try:
        url, httpd = start_server()
    except Exception as error:  # noqa: BLE001 - show any start-up problem to the user
        show_error(f'SmartEdu іске қосылмады:\n{error}')
        return 1
    print(url, flush=True)
    if os.environ.get('SMARTEDU_HEADLESS'):          # used by tests / CI
        threading.Event().wait()
    try:
        import webview
    except ImportError:
        import webbrowser                             # source run without pywebview
        webbrowser.open(url)
        print('pywebview орнатылмаған: SmartEdu браузерде ашылды. Терезені жабу үшін Ctrl+C.', flush=True)
        threading.Event().wait()
        return 0
    try:
        webview.settings['ALLOW_DOWNLOADS'] = True    # "Видеоны жүктеу" button
    except (AttributeError, TypeError):
        pass
    webview.create_window(APP_TITLE, url, width=1320, height=860, min_size=(380, 600), text_select=True)
    try:
        webview.start(private_mode=False)              # keep the language choice and login between launches
    except TypeError:
        webview.start()
    if httpd:
        httpd.shutdown()
    return 0


if __name__ == '__main__':
    sys.exit(main())
