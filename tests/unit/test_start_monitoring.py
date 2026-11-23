import errno
import socket
from types import SimpleNamespace

import pytest

from scripts import start_monitoring as launcher


def test_duplicate_service_is_skipped_and_lock_releases_after_exit(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "RUNTIME", tmp_path)
    with launcher.service_lock("worker") as first:
        assert first
        assert launcher.run_service("worker") == launcher.ALREADY_RUNNING
        with launcher.service_lock("beat") as separate:
            assert separate
    with launcher.service_lock("worker") as restarted:
        assert restarted


def test_healthy_configured_broker_does_not_require_docker(monkeypatch):
    monkeypatch.setattr(launcher, "get_settings", lambda: SimpleNamespace(redis_url="redis://example/2"))
    monkeypatch.setattr(launcher, "ping", lambda url: True)
    launcher.ensure_broker()


@pytest.mark.parametrize("url", ["redis://other-host:6379", "rediss://localhost", "redis://user:password@localhost"])
def test_unavailable_custom_broker_is_never_replaced(url, monkeypatch):
    monkeypatch.setattr(launcher, "get_settings", lambda: SimpleNamespace(redis_url=url, app_env="development"))
    monkeypatch.setattr(launcher, "ping", lambda url: False)
    with pytest.raises(RuntimeError, match="configured Redis"):
        launcher.ensure_broker()


def test_local_provision_requires_refused_connection_and_verified_ping(monkeypatch):
    monkeypatch.setattr(launcher, "get_settings", lambda: SimpleNamespace(redis_url="redis://localhost:6379/0", app_env="development"))
    monkeypatch.setattr(launcher, "ping", lambda url: False)
    def denied(*args, **kwargs):
        raise PermissionError(errno.EACCES, "denied")

    monkeypatch.setattr(socket, "create_connection", denied)
    with pytest.raises(RuntimeError, match="socket error"):
        launcher.ensure_broker()

    def refused(*args, **kwargs):
        raise ConnectionRefusedError(errno.ECONNREFUSED, "refused")

    monkeypatch.setattr(socket, "create_connection", refused)
    monkeypatch.setattr(launcher.shutil, "which", lambda name: "docker")
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(launcher.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="verify Redis PING"):
        launcher.ensure_broker()
    assert len(calls) == 2 and "--host" in calls[0] and "compose" in calls[1]
