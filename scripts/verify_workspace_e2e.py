"""End-to-End Verification of ORION Workspace, APIs, and Sandbox Integration."""

import json
import urllib.parse
import urllib.request
from typing import Any

BASE_URL = "http://127.0.0.1:8000"


def request_json(
    path: str,
    method: str = "GET",
    data: dict[str, Any] | None = None,
    cookie: str | None = None,
) -> tuple[int, Any, str | None]:
    url = f"{BASE_URL}{path}"
    headers = {"Content-Type": "application/json"}
    if cookie:
        headers["Cookie"] = cookie

    body = json.dumps(data).encode("utf-8") if data else None
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            resp_cookie = resp.headers.get("Set-Cookie")
            res_data = json.loads(resp.read().decode("utf-8")) if resp.length != 0 else {}
            return resp.status, res_data, resp_cookie
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8")
        try:
            return e.code, json.loads(error_body), None
        except Exception:
            return e.code, {"detail": error_body}, None


def main() -> None:
    print("=====================================================================")
    print("  ORION Workspace & Interactive Execution End-to-End Verification   ")
    print("=====================================================================")

    # 1. Dev Login to get session cookie
    print("[*] Step 1: Authenticating as dev user...")
    status, login_res, cookie = request_json(
        "/auth/login/dev",
        method="POST",
        data={"github_user_id": 99999, "display_name": "E2E Tester", "role": "admin"},
    )
    assert status == 200, f"Login failed: {login_res}"
    clean_cookie = cookie.split(";")[0] if cookie else ""
    print(f"    -> Authenticated as {login_res['user']['display_name']} ({clean_cookie[:25]}...)")

    # 2. Create interactive engineering session
    print("[*] Step 2: Creating interactive pairing session with initial prompt...")
    session_payload = {
        "title": "E2E Test Session",
        "model": "claude-3-5-sonnet-latest",
        "mode": "autonomous",
        "initial_prompt": "Diagnose the test suite and verify current workspace files.",
    }
    status, session, _ = request_json(
        "/api/v1/sessions", method="POST", data=session_payload, cookie=clean_cookie
    )
    assert status == 201, f"Failed to create session: {session}"
    session_id = session["id"]
    sandbox_id = session["sandbox_id"]
    print(f"    -> Session created: {session_id}")
    print(f"    -> Sandbox attached: {sandbox_id}")

    # 3. Retrieve messages timeline
    print("[*] Step 3: Fetching agent message timeline...")
    status, messages, _ = request_json(f"/api/v1/sessions/{session_id}/messages", cookie=clean_cookie)
    assert status == 200
    assert len(messages) >= 2
    print(f"    -> Initial messages count: {len(messages)}")
    print(f"    -> User prompt: {messages[0]['content']}")
    print(f"    -> Agent plan: {messages[1]['content'][:80]}...")

    # 4. Fetch sandbox file tree
    print("[*] Step 4: Fetching live sandbox directory tree...")
    status, file_tree, _ = request_json(f"/api/v1/workspaces/{session_id}/files", cookie=clean_cookie)
    assert status == 200
    print(f"    -> Files at root: {[f['name'] for f in file_tree]}")

    # 5. Write and save new file into sandbox
    print("[*] Step 5: Editing and saving a file directly into sandbox...")
    status, save_res, _ = request_json(
        f"/api/v1/workspaces/{session_id}/files/content",
        method="PUT",
        data={"path": "src/calculator.py", "content": "def add(a, b):\n    return a + b\n"},
        cookie=clean_cookie,
    )
    assert status == 200 and save_res.get("success"), f"Save failed: {save_res}"
    print("    -> File saved: src/calculator.py")

    # 6. Read back file from sandbox
    print("[*] Step 6: Reading back saved file from sandbox...")
    status, read_res, _ = request_json(
        f"/api/v1/workspaces/{session_id}/files/content?path=src/calculator.py",
        cookie=clean_cookie,
    )
    assert status == 200
    assert "return a + b" in read_res["content"]
    print(f"    -> File read verified ({read_res['size']} bytes)")

    # 7. Check live git diff
    print("[*] Step 7: Inspecting live git diff...")
    status, diff_res, _ = request_json(f"/api/v1/workspaces/{session_id}/git/diff", cookie=clean_cookie)
    assert status == 200
    print("    -> Git diff calculated successfully:")
    for line in diff_res["diff"].splitlines()[:6]:
        print(f"       {line}")

    # 8. Execute command in sandbox terminal
    print("[*] Step 8: Executing command in sandbox terminal...")
    status, term_res, _ = request_json(
        f"/api/v1/workspaces/{session_id}/terminal/exec",
        method="POST",
        data={
            "command": "python -c \"import sys; print('Python', sys.version.split()[0], 'running in sandbox')\""
        },
        cookie=clean_cookie,
    )
    assert status == 200 and term_res["exit_code"] == 0, f"Command failed: {term_res}"
    print(f"    -> Exit code: {term_res['exit_code']} ({term_res['duration_ms']}ms)")
    print(f"    -> stdout: {term_res['stdout'].strip()}")

    # 9. Clean up session
    print("[*] Step 9: Cleaning up session and sandbox...")
    status, _, _ = request_json(f"/api/v1/sessions/{session_id}", method="DELETE", cookie=clean_cookie)
    assert status == 204 or status == 200
    print("    -> Session deleted.")

    print("\n=====================================================================")
    print("  ALL E2E WORKSPACE & SANDBOX SCENARIOS PASSED WITH ZERO ERRORS!    ")
    print("=====================================================================")


if __name__ == "__main__":
    main()
