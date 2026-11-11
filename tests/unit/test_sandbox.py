"""Unit tests for Sandbox adapter, path isolation, and environment sanitization (Deliverable P2-03)."""

import os
import sys

import pytest
from orion_worker.sandbox import LocalIsolatedSandboxAdapter


@pytest.mark.asyncio
async def test_sandbox_lifecycle_and_exec() -> None:
    """Verifies creation, file editing, command execution, and destruction."""
    adapter = LocalIsolatedSandboxAdapter()
    run_id = "test-run-123"

    sandbox_id = await adapter.create(run_id=run_id, image_digest="sha256:test", limits={})
    assert sandbox_id in adapter.active_sandboxes

    # Edit file
    await adapter.edit(sandbox_id, "hello.py", "print('hello from sandbox')\n")
    content = await adapter.collect_artifact(sandbox_id, "hello.py")
    assert "hello from sandbox" in content

    # Execute command
    res = await adapter.exec(sandbox_id, argv=[sys.executable, "hello.py"])
    assert res["exit_code"] == 0
    assert "hello from sandbox" in res["stdout"]
    assert res["timed_out"] is False

    # Destroy
    await adapter.destroy(sandbox_id)
    assert sandbox_id not in adapter.active_sandboxes


@pytest.mark.asyncio
async def test_sandbox_path_traversal_blocked() -> None:
    """Verifies that attempts to escape the sandbox root raise PermissionError."""
    adapter = LocalIsolatedSandboxAdapter()
    sandbox_id = await adapter.create(run_id="traversal-run", image_digest="sha256:test", limits={})

    with pytest.raises(PermissionError) as exc_info:
        await adapter.edit(sandbox_id, "../../escaped.txt", "malicious payload")
    assert "Path traversal detected" in str(exc_info.value)

    await adapter.destroy(sandbox_id)


@pytest.mark.asyncio
async def test_sandbox_environment_sanitization() -> None:
    """Verifies that host secrets in os.environ are stripped from sandbox processes."""
    os.environ["SECRET_TEST_TOKEN"] = "host_secret_token_12345"

    adapter = LocalIsolatedSandboxAdapter()
    sandbox_id = await adapter.create(run_id="env-run", image_digest="sha256:test", limits={})

    # Script checks if SECRET_TEST_TOKEN is visible
    check_script = "import os; print('ENV_MATCH=' + str('SECRET_TEST_TOKEN' in os.environ))\n"
    await adapter.edit(sandbox_id, "check_env.py", check_script)

    res = await adapter.exec(sandbox_id, argv=[sys.executable, "check_env.py"])
    assert "ENV_MATCH=False" in res["stdout"]

    await adapter.destroy(sandbox_id)


@pytest.mark.asyncio
async def test_sandbox_timeout_handling() -> None:
    """Verifies that commands exceeding timeout are killed and marked timed_out."""
    adapter = LocalIsolatedSandboxAdapter()
    sandbox_id = await adapter.create(run_id="timeout-run", image_digest="sha256:test", limits={})

    sleep_script = "import time; time.sleep(5); print('done')\n"
    await adapter.edit(sandbox_id, "sleep.py", sleep_script)

    res = await adapter.exec(sandbox_id, argv=[sys.executable, "sleep.py"], timeout_s=1)
    assert res["timed_out"] is True
    assert res["exit_code"] == -1
    assert "timed out after 1s" in res["stderr"]

    await adapter.destroy(sandbox_id)
