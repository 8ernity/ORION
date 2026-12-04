"""Start ORION's local broker, worker and scheduler without restarting the API."""

import argparse
import errno
import os
import shutil
import socket
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from orion_api.config import get_settings
from redis import Redis, RedisError

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / ".orion-monitor"
SERVICES = ("worker", "beat")
ALREADY_RUNNING = 10


def ping(url: str) -> bool:
    try:
        with Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2) as broker:
            return bool(broker.ping())
    except RedisError:
        return False


def ensure_broker() -> None:
    settings = get_settings()
    if ping(settings.redis_url):
        return
    url = urlsplit(settings.redis_url)
    if (settings.app_env != "development" or url.scheme != "redis" or
        url.hostname not in {"localhost", "127.0.0.1"} or (url.port or 6379) != 6379 or
        url.username is not None or url.password is not None or url.query):
        raise RuntimeError("The configured Redis service did not answer PING. Check its address and credentials.")
    # Provision only an unused loopback port. A denied connection, authentication
    # failure or existing listener is not evidence that the port is free.
    # Windows loopback SYN retries take ~2.1s before raising ECONNREFUSED (10061).
    try:
        with socket.create_connection(("127.0.0.1", 6379), timeout=5):
            raise RuntimeError("Port 6379 has a listener, but Redis PING failed. Check the existing service.")
    except OSError as exc:
        if exc.errno not in (errno.ECONNREFUSED, 10061):
            raise RuntimeError(f"Cannot reach local Redis on port 6379 (socket error {exc.errno}).") from exc
    docker = shutil.which("docker")
    if not docker:
        raise RuntimeError("Start Redis on localhost:6379 or install Docker Desktop to run the local broker.")
    # Use the local Linux engine explicitly. A developer's active Docker context
    # may point to a remote deployment.
    endpoint = ("npipe:////./pipe/dockerDesktopLinuxEngine" if os.name == "nt"
                else "unix:///var/run/docker.sock")
    cli = [docker, "--host", endpoint]
    if subprocess.run([*cli, "info"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8).returncode:
        raise RuntimeError("Start Docker Desktop's Linux engine or a local Redis server, then retry.")
    subprocess.run([*cli, "compose", "-p", "orion-local-monitor", "-f", str(ROOT / "infra/redis-local.yml"),
                    "up", "-d", "--wait", "redis"], check=True, timeout=180)
    if not ping(settings.redis_url):
        raise RuntimeError("The broker started but ORION could not verify Redis PING on localhost:6379.")


@contextmanager
def service_lock(service: str) -> Iterator[bool]:
    RUNTIME.mkdir(exist_ok=True)
    with (RUNTIME / f"{service}.lock").open("a+b") as handle:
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
        yield True  # Closing the handle releases the OS lock, including after a crash.


def run_service(service: str) -> int:
    with service_lock(service) as acquired:
        if not acquired:
            return ALREADY_RUNNING
        from orion_worker.tasks import celery_app
        if service == "worker":
            return celery_app.worker_main(["worker", "--pool=solo", "--loglevel=INFO"]) or 0
        return celery_app.start(["beat", "--loglevel=INFO", "--schedule", str(RUNTIME / "celerybeat-schedule")]) or 0


def start() -> None:
    ensure_broker()
    print("Redis PING succeeded.")
    RUNTIME.mkdir(exist_ok=True)
    for service in SERVICES:
        with (RUNTIME / f"{service}.log").open("ab") as log:
            proc = subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve()), "--service", service],
                cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
                start_new_session=os.name != "nt",
            )
        try:
            status = proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            print(f"Requested ORION {service} startup. See {RUNTIME / (service + '.log')}.")
        else:
            if status == ALREADY_RUNNING:
                print(f"The ORION {service} is already running.")
            else:
                raise RuntimeError(f"The {service} exited ({status}). See {RUNTIME / (service + '.log')}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--service", choices=SERVICES, help=argparse.SUPPRESS)
    args = parser.parse_args()
    os.chdir(ROOT)
    try:
        if args.service:
            sys.exit(run_service(args.service))
        start()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"Monitoring unavailable: {error}")
