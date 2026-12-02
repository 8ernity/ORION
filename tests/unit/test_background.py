"""Background app: login autostart, single instance, API supervision and tray icon."""

import json
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from orion_api import background
from orion_api.cli import build_parser


class FakeKey:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeWinreg:
    HKEY_CURRENT_USER = "HKCU"
    KEY_SET_VALUE = 2
    KEY_READ = 1
    REG_SZ = 1

    def __init__(self):
        self.values = {}

    def OpenKey(self, hive, path, reserved, access):  # noqa: N802 - mirrors winreg
        assert hive == "HKCU" and path == background.RUN_KEY
        return FakeKey(self.values)

    def SetValueEx(self, key, name, reserved, kind, value):  # noqa: N802
        key.store[name] = value

    def DeleteValue(self, key, name):  # noqa: N802
        if name not in key.store:
            raise FileNotFoundError(name)
        del key.store[name]

    def QueryValueEx(self, key, name):  # noqa: N802
        if name not in key.store:
            raise FileNotFoundError(name)
        return key.store[name], self.REG_SZ


@pytest.fixture
def fake_registry(monkeypatch):
    registry = FakeWinreg()
    monkeypatch.setattr(background, "_winreg", lambda: registry)
    return registry


def test_login_command_runs_without_a_console_and_uses_the_project_packages(tmp_path):
    import sysconfig

    root = tmp_path / "My Projects" / "ORION"
    args = background.launcher_arguments(root)
    assert args[1] == "-c"
    code = args[2]
    compile(code, "<launcher>", "exec")  # the one-liner must be valid Python
    assert repr(sysconfig.get_paths()["purelib"]) in code
    assert repr(str(root)) in code and "'--python'" in code
    assert '"' not in code  # safe inside the quoted registry command
    assert background.autostart_command(root) == background.subprocess.list2cmdline(args)


def test_supervisor_uses_the_given_interpreter_for_the_api(tmp_path):
    assert background.ApiSupervisor(tmp_path, python="C:/venv/python.exe").command()[0] == "C:/venv/python.exe"
    assert background.ApiSupervisor(tmp_path).command()[0] == background.console_python()


def test_autostart_install_status_and_uninstall(fake_registry, tmp_path):
    assert background.installed_autostart_command() is None
    command = background.install_autostart(tmp_path)
    assert fake_registry.values[background.RUN_VALUE] == command
    assert background.installed_autostart_command() == command
    assert background.uninstall_autostart() is True
    assert background.uninstall_autostart() is False
    assert background.installed_autostart_command() is None


def test_install_starts_background_unless_no_start(fake_registry, tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(background, "start_detached", lambda root: started.append(root))
    assert background.main(["install", "--root", str(tmp_path), "--no-start"]) == 0
    assert started == []
    assert background.main(["install", "--root", str(tmp_path)]) == 0
    assert started == [tmp_path.resolve()]


def test_backoff_doubles_on_quick_failures_and_resets_after_healthy_run():
    delay = background.RESTART_MIN_SECONDS
    seen = []
    for _ in range(8):
        delay = background.next_backoff(delay, 1.0)
        seen.append(delay)
    assert seen[:3] == [10.0, 20.0, 40.0]
    assert max(seen) == background.RESTART_MAX_SECONDS
    assert background.next_backoff(delay, background.HEALTHY_AFTER_SECONDS) == background.RESTART_MIN_SECONDS


def test_only_one_background_instance_can_hold_the_lock(tmp_path):
    with background.single_instance(tmp_path) as first:
        assert first
        with background.single_instance(tmp_path) as second:
            assert not second
    with background.single_instance(tmp_path) as again:
        assert again


def test_probe_distinguishes_orion_other_and_free_ports(monkeypatch):
    @contextmanager
    def open_socket(*args, **kwargs):
        yield

    def respond(body):
        @contextmanager
        def urlopen(url, timeout):
            yield SimpleNamespace(read=lambda n: body)

        return urlopen

    monkeypatch.setattr(background.socket, "create_connection", open_socket)
    monkeypatch.setattr(background.urllib.request, "urlopen", respond(json.dumps({"service": "orion"}).encode()))
    assert background.probe_api(8000) == "orion"
    monkeypatch.setattr(background.urllib.request, "urlopen", respond(b'{"service": "other-app"}'))
    assert background.probe_api(8000) == "other"
    monkeypatch.setattr(background.urllib.request, "urlopen", respond(b"<html>not json</html>"))
    assert background.probe_api(8000) == "other"

    def refuse(*args, **kwargs):
        raise ConnectionRefusedError

    monkeypatch.setattr(background.socket, "create_connection", refuse)
    assert background.probe_api(8000) == "none"


class FakeStop:
    """Event stand-in: any wait() ends the supervisor loop."""

    def __init__(self):
        self.flag = False

    def is_set(self):
        return self.flag

    def set(self):
        self.flag = True

    def wait(self, timeout=None):
        self.flag = True
        return True


def make_supervisor(tmp_path, monkeypatch, probe):
    supervisor = background.ApiSupervisor(tmp_path)
    supervisor._stop = FakeStop()
    monkeypatch.setattr(background, "probe_api", lambda port, timeout=1.5: probe)
    return supervisor


def test_supervisor_enables_embedded_worker_for_the_api_it_launches(tmp_path):
    supervisor = background.ApiSupervisor(tmp_path, 8123)
    command = supervisor.command()
    assert command[1:4] == ["-m", "uvicorn", "orion_api.main:app"]
    assert command[command.index("--host") + 1] == "127.0.0.1"
    assert command[command.index("--port") + 1] == "8123"
    assert supervisor.environment()["ORION_EMBEDDED_WORKER"] == "true"


def test_supervisor_attaches_to_a_running_orion_api_instead_of_starting_another(tmp_path, monkeypatch):
    supervisor = make_supervisor(tmp_path, monkeypatch, "orion")
    monkeypatch.setattr(supervisor, "_run_once", lambda: pytest.fail("must not start a second API"))
    supervisor._run()
    assert supervisor.state == "attached"


def test_supervisor_reports_port_conflict_without_killing_the_other_program(tmp_path, monkeypatch):
    supervisor = make_supervisor(tmp_path, monkeypatch, "other")
    monkeypatch.setattr(supervisor, "_run_once", lambda: pytest.fail("port is taken"))
    supervisor._run()
    assert supervisor.state == "error" and "Port 8000" in supervisor.detail


def test_supervisor_restarts_a_crashed_api_with_backoff(tmp_path, monkeypatch):
    supervisor = make_supervisor(tmp_path, monkeypatch, "none")

    def crash():
        supervisor._process = SimpleNamespace(returncode=3)

    monkeypatch.setattr(supervisor, "_run_once", crash)
    supervisor._run()
    assert supervisor.state == "error"
    assert "exit 3" in supervisor.detail and "restarting in 5s" in supervisor.detail


def test_supervisor_notifies_listeners_only_when_state_changes(tmp_path):
    supervisor = background.ApiSupervisor(tmp_path)
    changes = []
    supervisor.on_change(lambda: changes.append(supervisor.state))
    supervisor._set("running", "ok")
    supervisor._set("running", "ok")
    supervisor._set("error", "down")
    assert changes == ["running", "error"]


def test_tray_icon_is_the_orion_logo_with_a_badge_only_when_attention_is_needed():
    pytest.importorskip("PIL")
    assert background.TRAY_ICON_ASSET.exists()
    plain = background.make_icon_image("running")
    size = background.TRAY_ICON_SIZE
    assert plain.size == (size, size)
    assert plain.getchannel("A").getbbox() is not None  # the logo is drawn, not an empty image
    assert background.make_icon_image("attached").tobytes() == plain.tobytes()
    for state, color in background.BADGE_COLORS.items():
        badged = background.make_icon_image(state)
        assert badged.getpixel(background.BADGE_CENTER)[:3] == color
        assert badged.tobytes() != plain.tobytes()


def test_tray_tooltip_is_just_the_name_while_scanning():
    assert background.TRAY_NAME == "ORION background scanning"
    assert background.tray_title("running", "ORION is scanning in the background") == "ORION background scanning"
    assert background.tray_title("attached", "Using the ORION API that is already running") == "ORION background scanning"
    assert background.tray_title("error", "Port 8000 is used by another program") == (
        "ORION background scanning: Port 8000 is used by another program"
    )
    assert len(background.tray_title("error", "x" * 500)) == 127


def test_cli_exposes_the_background_command():
    args = build_parser().parse_args(["background", "install", "--no-start"])
    assert args.background_args == ["install", "--no-start"]


def test_default_root_is_the_project_folder():
    assert (Path(background.default_root()) / "pyproject.toml").exists()
