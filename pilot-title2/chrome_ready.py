"""Bound Chrome DevTools discovery to its child process and IPv4 loopback."""
from contextlib import contextmanager
import errno
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time


class BrowserReadinessError(RuntimeError):
    pass


_ANNOUNCEMENT = "DevTools listening on "
_BROWSER = re.compile(
    r"ws://127\.0\.0\.1:([1-9][0-9]{0,4})/devtools/browser/"
    r"([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})"
)
_MAX_RESPONSE = 65536


def announcement(line):
    if not line.startswith(_ANNOUNCEMENT):
        return None
    match = _BROWSER.fullmatch(line[len(_ANNOUNCEMENT):])
    if not match or int(match[1]) > 65535:
        raise BrowserReadinessError("Chrome announced an invalid loopback endpoint")
    return int(match[1]), match[2]


def loopback_json(port, path, timeout):
    conn = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", path, headers={"Connection": "close"})
        with conn.getresponse() as response:
            if response.status == 503:
                return None
            if response.status != 200:
                raise BrowserReadinessError(f"Chrome discovery returned HTTP {response.status}")
            body = response.read(_MAX_RESPONSE + 1)
    except (OSError, HTTPException):
        return None
    finally:
        conn.close()
    if len(body) > _MAX_RESPONSE:
        raise BrowserReadinessError("Chrome discovery response exceeded size limit")
    try:
        return json.loads(body)
    except (ValueError, UnicodeError) as exc:
        raise BrowserReadinessError("Chrome discovery returned invalid JSON") from exc


def discover_page(port, key, timeout=0.5):
    base = f"ws://127.0.0.1:{port}/devtools/"
    version = loopback_json(port, "/json/version", timeout)
    if version is None:
        return None
    if not isinstance(version, dict) or version.get("webSocketDebuggerUrl") != f"{base}browser/{key}":
        raise BrowserReadinessError("Chrome browser identity did not match its announcement")
    targets = loopback_json(port, "/json/list", timeout)
    if targets is None or targets == []:
        return None
    if not isinstance(targets, list) or any(not isinstance(item, dict) for item in targets):
        raise BrowserReadinessError("Chrome returned an invalid target list")
    pages = [item for item in targets if item.get("type") == "page"]
    if not pages:
        return None
    if len(pages) != 1 or pages[0].get("url") != "about:blank":
        raise BrowserReadinessError("Chrome did not expose exactly one initial blank page")
    page = pages[0].get("webSocketDebuggerUrl")
    if not isinstance(page, str) or not re.fullmatch(re.escape(f"{base}page/") + r"[A-Za-z0-9_-]{1,128}", page):
        raise BrowserReadinessError("Chrome exposed an invalid loopback page endpoint")
    return page


def wait_for_page(proc, stderr_path, max_wait):
    started = time.monotonic()
    endpoint = None
    last_page = None
    phase = "waiting for Chrome announcement"
    with stderr_path.open("rb") as reader:
        while (remaining := max_wait - (time.monotonic() - started)) > 0:
            if proc.poll() is not None:
                raise BrowserReadinessError(f"Chrome exited during discovery (exit {proc.returncode})")
            while raw := reader.readline(8192):
                if reader.tell() > 1024 * 1024 or len(raw) == 8192:
                    raise BrowserReadinessError("Chrome startup output exceeded size limit")
                if not raw.endswith(b"\n"):
                    reader.seek(-len(raw), 1)
                    break
                found = announcement(raw.decode("utf-8", errors="replace").rstrip("\r\n"))
                if found:
                    if endpoint is not None and found != endpoint:
                        raise BrowserReadinessError("Chrome announced conflicting browser identities")
                    endpoint = found
            if last_page:
                elapsed = time.monotonic() - started
                print(f"Chrome DevTools discovery verified in {elapsed:.2f}s", flush=True)
                return last_page
            if endpoint is not None:
                phase = "waiting for the announced browser and blank page"
                last_page = discover_page(*endpoint, timeout=min(0.3, remaining / 2))
            if not last_page:
                time.sleep(min(0.05, remaining))
    raise BrowserReadinessError(f"Chrome DevTools discovery timed out: {phase}")


def remove_profile(root):
    for attempt in range(6):
        try:
            shutil.rmtree(root)
            return
        except OSError as exc:
            if exc.errno == errno.ENOENT and not root.exists():
                return
            if exc.errno != errno.ENOTEMPTY or attempt == 5:
                raise
            time.sleep(0.1)


@contextmanager
def profile_directory():
    root = Path(tempfile.mkdtemp())
    primary = None
    try:
        yield root
    except BaseException as exc:
        primary = exc
        raise
    finally:
        try:
            remove_profile(root)
        except OSError as exc:
            note = f"Chrome profile cleanup refused (errno {exc.errno})"
            if primary is not None:
                primary.add_note(note)
            else:
                raise BrowserReadinessError(note) from None


@contextmanager
def chrome_page(max_wait=30.0):
    with profile_directory() as root:
        profile = root / "profile"
        profile.mkdir()
        log = root / "chrome.stderr"
        with log.open("wb") as stderr:
            proc = subprocess.Popen(
                [
                    "google-chrome", "--headless", "--disable-background-networking",
                    "--no-proxy-server", "--remote-debugging-port=0",
                    f"--user-data-dir={profile}", "about:blank",
                ],
                stderr=stderr,
            )
        try:
            yield wait_for_page(proc, log, max_wait)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3)
