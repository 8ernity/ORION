"""ORION background app: tray icon, API supervisor and Windows login autostart.

``python -m orion_api.background run`` starts the ORION API with its embedded worker
(``ORION_EMBEDDED_WORKER=true``), keeps it running, and shows a tray icon. It needs no
Docker, Redis or open terminal. ``install`` registers it to start when the user logs in.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

logger = logging.getLogger("orion.background")

API_HOST = "127.0.0.1"
API_PORT = 8000
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "ORION Background"
ALREADY_RUNNING = 10
RESTART_MIN_SECONDS = 5.0
RESTART_MAX_SECONDS = 120.0
HEALTHY_AFTER_SECONDS = 60.0

TRAY_NAME = "ORION background scanning"
TRAY_ICON_ASSET = Path(__file__).parent / "assets" / "orion-tray.png"
TRAY_ICON_SIZE = 128
# A small corner badge appears only when something needs attention; the logo is shown plain otherwise.
BADGE_COLORS: dict[str, tuple[int, int, int]] = {
    "starting": (251, 191, 36),
    "error": (248, 113, 113),
    "stopped": (148, 163, 184),
}
BADGE_CENTER = (100, 100)
BADGE_RADIUS = 20


def default_root() -> Path:
    """Repository root when running from a source checkout."""
    return Path(__file__).resolve().parents[4]


def runtime_dir(root: Path) -> Path:
    return root / ".orion-monitor"


def _sibling_python(name: str) -> str:
    exe = Path(sys.executable)
    candidate = exe.with_name(name)
    return str(candidate if candidate.exists() else exe)


def console_python() -> str:
    """The project interpreter (inside the venv) used to run the API."""
    return _sibling_python("python.exe")


def gui_python() -> str:
    """A windowless interpreter that does not open a console.

    A venv's own ``pythonw.exe`` is a launcher that starts a console ``python.exe`` child,
    which opens a visible terminal window. The base interpreter's ``pythonw.exe`` has no
    such child, so it is used directly and pointed at the venv's packages.
    """
    base = Path(sys.base_prefix) / "pythonw.exe"
    return str(base) if base.exists() else _sibling_python("pythonw.exe")


def launcher_arguments(root: Path) -> list[str]:
    """Command line that starts the background app with no console window."""
    import sysconfig

    code = (
        "import site,sys;"
        f"site.addsitedir({sysconfig.get_paths()['purelib']!r});"
        "import orion_api.background as b;"
        f"sys.exit(b.main(['run','--root',{str(root)!r},'--python',{console_python()!r}]))"
    )
    return [gui_python(), "-c", code]


def autostart_command(root: Path) -> str:
    return subprocess.list2cmdline(launcher_arguments(root))


def next_backoff(current: float, ran_seconds: float) -> float:
    """Delay before restarting a stopped API: doubles on quick failures, resets after a healthy run."""
    if ran_seconds >= HEALTHY_AFTER_SECONDS:
        return RESTART_MIN_SECONDS
    return min(RESTART_MAX_SECONDS, max(RESTART_MIN_SECONDS, current * 2))


# ---------------------------------------------------------------------------
# Windows login autostart (per user, no administrator rights)
# ---------------------------------------------------------------------------


def _winreg() -> Any:
    if sys.platform != "win32":
        raise RuntimeError("Starting ORION at login is only supported on Windows.")
    import winreg

    return winreg


def install_autostart(root: Path) -> str:
    winreg = _winreg()
    command = autostart_command(root)
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, command)
    return command


def uninstall_autostart() -> bool:
    """Removes the login entry. Returns False when it was not installed."""
    winreg = _winreg()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, RUN_VALUE)
    except FileNotFoundError:
        return False
    return True


def installed_autostart_command() -> str | None:
    winreg = _winreg()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, RUN_VALUE)
    except FileNotFoundError:
        return None
    return str(value)


# ---------------------------------------------------------------------------
# Single instance and API probing
# ---------------------------------------------------------------------------


@contextlib.contextmanager
def single_instance(root: Path) -> Iterator[bool]:
    """Holds an OS file lock for the life of the process. Yields False if another copy runs."""
    runtime = runtime_dir(root)
    runtime.mkdir(exist_ok=True)
    with (runtime / "background.lock").open("a+b") as handle:
        handle.seek(0)
        try:
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            yield False
            return
        yield True  # Closing the handle releases the lock, including after a crash.


def probe_api(port: int, timeout: float = 1.5) -> str:
    """Returns 'orion' (healthy ORION API), 'other' (port taken or not ready) or 'none' (free)."""
    try:
        with socket.create_connection((API_HOST, port), timeout=timeout):
            pass
    except OSError:
        return "none"
    try:
        with urllib.request.urlopen(f"http://{API_HOST}:{port}/health/live", timeout=timeout) as response:
            data = json.loads(response.read(4096).decode("utf-8", errors="ignore"))
    except Exception:
        return "other"
    return "orion" if isinstance(data, dict) and data.get("service") == "orion" else "other"


# ---------------------------------------------------------------------------
# API supervisor
# ---------------------------------------------------------------------------


class ApiSupervisor:
    """Keeps one ORION API (with its embedded worker) running and reports its state."""

    def __init__(self, root: Path, port: int = API_PORT, python: str | None = None) -> None:
        self.root = root
        self.port = port
        self.python = python or console_python()
        self.state = "starting"
        self.detail = "Starting ORION..."
        self.log_path = runtime_dir(root) / "background-api.log"
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._process: subprocess.Popen[bytes] | None = None
        self._listeners: list[Callable[[], None]] = []

    def on_change(self, callback: Callable[[], None]) -> None:
        self._listeners.append(callback)

    def _set(self, state: str, detail: str) -> None:
        if (state, detail) == (self.state, self.detail):
            return
        self.state, self.detail = state, detail
        logger.info("%s: %s", state, detail)
        for callback in self._listeners:
            with contextlib.suppress(Exception):
                callback()

    def command(self) -> list[str]:
        return [
            self.python, "-m", "uvicorn", "orion_api.main:app",
            "--host", API_HOST, "--port", str(self.port),
        ]

    def environment(self) -> dict[str, str]:
        return {**os.environ, "ORION_EMBEDDED_WORKER": "true"}

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="orion-api-supervisor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._kill_process()
        if self._thread is not None:
            self._thread.join(timeout=15)
        self._set("stopped", "ORION background is stopped")

    def _kill_process(self) -> None:
        process = self._process
        if process is None or process.poll() is not None:
            return
        if sys.platform == "win32":
            # The venv launcher starts the real interpreter as a child: end the whole tree.
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            process.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=10)

    def _run(self) -> None:
        backoff = RESTART_MIN_SECONDS / 2
        while not self._stop.is_set():
            existing = probe_api(self.port)
            if existing == "orion":
                self._set("attached", "Using the ORION API that is already running")
                self._stop.wait(10)
                continue
            if existing == "other":
                self._set("error", f"Port {self.port} is used by another program")
                self._stop.wait(15)
                continue
            started = time.monotonic()
            self._run_once()
            if self._stop.is_set():
                break
            backoff = next_backoff(backoff, time.monotonic() - started)
            code = self._process.returncode if self._process is not None else None
            self._set("error", f"ORION stopped (exit {code}); restarting in {int(backoff)}s")
            self._stop.wait(backoff)

    def _run_once(self) -> None:
        runtime_dir(self.root).mkdir(exist_ok=True)
        self._set("starting", "Starting ORION...")
        with self.log_path.open("ab") as log:
            self._process = subprocess.Popen(
                self.command(),
                cwd=self.root,
                env=self.environment(),
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            while self._process.poll() is None and not self._stop.is_set():
                if probe_api(self.port) == "orion":
                    self._set("running", "ORION is scanning in the background")
                self._stop.wait(5)


# ---------------------------------------------------------------------------
# Tray icon
# ---------------------------------------------------------------------------


def tray_title(state: str, detail: str) -> str:
    """Tooltip text: just the name while scanning; the reason is appended when it needs attention."""
    if state in ("running", "attached"):
        return TRAY_NAME
    return f"{TRAY_NAME}: {detail}"[:127]  # Windows truncates tooltips at 127 characters


def make_icon_image(state: str) -> Any:
    """The ORION logo, with a small status badge when ORION is starting, stopped or in error."""
    from PIL import Image, ImageDraw

    size = (TRAY_ICON_SIZE, TRAY_ICON_SIZE)
    try:
        image = Image.open(TRAY_ICON_ASSET).convert("RGBA").resize(size, Image.Resampling.LANCZOS)
    except OSError:
        # Logo file missing from the install: fall back to a plain ring so the tray still works.
        image = Image.new("RGBA", size, (0, 0, 0, 0))
        ImageDraw.Draw(image).ellipse((8, 8, 120, 120), fill=(17, 17, 19, 255), outline=(52, 211, 153, 255), width=8)
    badge = BADGE_COLORS.get(state)
    if badge is not None:
        cx, cy = BADGE_CENTER
        draw = ImageDraw.Draw(image)
        draw.ellipse(
            (cx - BADGE_RADIUS, cy - BADGE_RADIUS, cx + BADGE_RADIUS, cy + BADGE_RADIUS),
            fill=(*badge, 255),
            outline=(17, 17, 19, 255),
            width=4,
        )
    return image


def _open_path(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)


def _run_tray(supervisor: ApiSupervisor, web_url: str) -> bool:
    """Shows the tray icon and blocks until Quit. Returns False if the tray is unavailable."""
    try:
        import pystray
    except Exception:
        logger.warning("Tray icon unavailable (pystray/Pillow not installed); running without it")
        return False

    def quit_app(icon: Any, _item: Any) -> None:
        supervisor.stop()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem(lambda _item: supervisor.detail, None, enabled=False),
        pystray.MenuItem("Open dashboard", lambda _icon, _item: webbrowser.open(web_url)),
        pystray.MenuItem("Open log", lambda _icon, _item: _open_path(supervisor.log_path)),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit ORION background", quit_app),
    )
    icon = pystray.Icon(
        "ORION", make_icon_image(supervisor.state), tray_title(supervisor.state, supervisor.detail), menu
    )

    def refresh() -> None:
        icon.icon = make_icon_image(supervisor.state)
        icon.title = tray_title(supervisor.state, supervisor.detail)
        icon.update_menu()

    supervisor.on_change(refresh)
    supervisor.start()
    icon.run()
    return True


def _wait_forever(supervisor: ApiSupervisor) -> None:
    supervisor.start()
    with contextlib.suppress(KeyboardInterrupt):
        while True:
            time.sleep(3600)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


_job_handle: Any = None  # Kept open for the life of the process; closing it ends the job.


def end_children_with_this_process() -> bool:
    """Windows: put this process in a job that kills every child when this process dies.

    Without it, force-ending the tray app would leave the API it started running with no
    owner. Children started afterwards join the job automatically. Returns False if the
    job could not be set up (the app still works; only the cleanup guarantee is lost).
    """
    global _job_handle
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    class IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
        )]

    class BasicLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimits),
            ("IoInfo", IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    job_object_limit_kill_on_job_close = 0x2000
    job_object_extended_limit_information = 9
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE

    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return False
    limits = ExtendedLimits()
    limits.BasicLimitInformation.LimitFlags = job_object_limit_kill_on_job_close
    if not kernel32.SetInformationJobObject(
        job, job_object_extended_limit_information, ctypes.byref(limits), ctypes.sizeof(limits)
    ):
        return False
    if not kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess()):
        return False
    _job_handle = job
    return True


def run_background(root: Path, port: int, tray: bool, python: str | None = None) -> int:
    os.chdir(root)
    runtime_dir(root).mkdir(exist_ok=True)
    logging.basicConfig(
        filename=runtime_dir(root) / "background.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    with single_instance(root) as acquired:
        if not acquired:
            print("ORION background is already running.")
            return ALREADY_RUNNING
        if not end_children_with_this_process():
            logger.warning("Could not create a cleanup job; a force-closed tray may leave the API running")
        supervisor = ApiSupervisor(root, port, python)
        try:
            ran_tray = False
            if tray:
                from orion_api.config import get_settings

                ran_tray = _run_tray(supervisor, get_settings().web_base_url)
            if not ran_tray:
                _wait_forever(supervisor)
        except Exception:
            # There is no console to show a traceback, so keep it in the log.
            logger.exception("ORION background stopped unexpectedly")
            return 1
        finally:
            supervisor.stop()
    return 0


def start_detached(root: Path) -> None:
    """Launches the background app without a window and without tying it to this terminal."""
    flags = 0
    if sys.platform == "win32":
        flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
    subprocess.Popen(
        launcher_arguments(root),
        cwd=root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )


def print_status(root: Path, port: int) -> int:
    with single_instance(root) as acquired:
        running = not acquired
    try:
        autostart = "yes" if installed_autostart_command() else "no"
    except RuntimeError:
        autostart = "not supported on this OS"
    api = {"orion": "responding", "other": "port in use / not ready", "none": "not running"}[
        probe_api(port)
    ]
    print(f"Background app running: {'yes' if running else 'no'}")
    print(f"Starts at login:        {autostart}")
    print(f"ORION API (port {port}):  {api}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="orion background", description="Run ORION in the background with a tray icon."
    )
    actions = parser.add_subparsers(dest="action", required=True)
    for name, help_text in (
        ("run", "Run in the foreground process (used by the login entry)"),
        ("install", "Start ORION at login and start it now"),
        ("uninstall", "Remove the start-at-login entry"),
        ("status", "Show whether ORION is running in the background"),
    ):
        sub = actions.add_parser(name, help=help_text)
        sub.add_argument("--root", type=Path, default=default_root(), help="ORION project folder")
        sub.add_argument("--port", type=int, default=API_PORT, help="API port (default 8000)")
        if name == "run":
            sub.add_argument("--no-tray", action="store_true", help="Run without a tray icon")
            sub.add_argument("--python", default=None, help="Interpreter used to run the API")
        if name == "install":
            sub.add_argument("--no-start", action="store_true", help="Register only; do not start now")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.root).resolve()
    if args.action == "run":
        return run_background(root, args.port, tray=not args.no_tray, python=args.python)
    if args.action == "install":
        command = install_autostart(root)
        print(f"ORION will start at login:\n  {command}")
        if not args.no_start:
            start_detached(root)
            print("Started ORION in the background. Look for its icon in the system tray.")
        return 0
    if args.action == "uninstall":
        removed = uninstall_autostart()
        print("Removed the start-at-login entry." if removed else "ORION was not set to start at login.")
        print("If ORION is running now, choose 'Quit ORION background' from its tray icon.")
        return 0
    return print_status(root, args.port)


if __name__ == "__main__":
    sys.exit(main())
