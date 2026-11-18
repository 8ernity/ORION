"""Setup security regression tests. HTTP fixtures are not live GitHub acceptance tests."""

import asyncio
import secrets
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from orion_api.auth.crypto import decrypt_token, encrypt_token
from orion_api.config import get_settings
from orion_api.services import github_setup_store as store
from orion_worker.github_broker import RealGitHubBroker


@pytest.fixture
def setup_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("ORION_GITHUB_SETUP_DIR", str(tmp_path / "github"))
    get_settings.cache_clear()
    settings = get_settings()
    for field in (
        "github_app_id",
        "github_client_id",
        "github_client_secret",
        "github_app_private_key",
        "github_private_key_path",
    ):
        monkeypatch.setattr(settings, field, None)
    return tmp_path / "github"


def app_credentials() -> dict[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return {
        "GITHUB_APP_ID": "123456",
        "GITHUB_APP_SLUG": "orion-test-app",
        "GITHUB_CLIENT_ID": "Iv1.fixture",
        "GITHUB_CLIENT_SECRET": secrets.token_urlsafe(32),
        "GITHUB_APP_PRIVATE_KEY": key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        ).decode(),
        "GITHUB_WEBHOOK_SECRET": secrets.token_urlsafe(32),
    }


def test_encrypted_store_updates_settings_and_worker_without_restart(setup_store: Path) -> None:
    credentials = app_credentials()
    legacy = encrypt_token("previous-token")
    store.save_credentials(credentials)
    disk = (setup_store / "credentials.enc").read_bytes()
    assert credentials["GITHUB_CLIENT_SECRET"].encode() not in disk
    assert b"PRIVATE KEY" not in disk
    assert get_settings().github_client_id == credentials["GITHUB_CLIENT_ID"]
    assert RealGitHubBroker(installation_id=7).app_id == credentials["GITHUB_APP_ID"]
    assert RealGitHubBroker(installation_id=7).private_key_pem == credentials["GITHUB_APP_PRIVATE_KEY"]
    token = encrypt_token("new-token")
    assert token.startswith("vault:") and "new-token" not in token
    assert decrypt_token(token) == "new-token"
    assert decrypt_token(legacy) == "previous-token"
    with pytest.raises(FileExistsError):
        store.save_credentials(credentials)
    with pytest.raises(ValueError):
        store.issue_setup_token()


def test_setup_capability_is_hashed_expiring_and_browser_bound(setup_store: Path) -> None:
    token = store.issue_setup_token()
    assert token.encode() not in (setup_store / "bootstrap.sqlite").read_bytes()
    with pytest.raises(ValueError):
        store.begin_setup("invalid", "browser")
    state = store.begin_setup(token, "browser")
    with pytest.raises(ValueError):
        store.consume_setup(state, "attacker")
    store.consume_setup(state, "browser")
    with pytest.raises(ValueError):
        store.consume_setup(state, "browser")
    with sqlite3.connect(setup_store / "bootstrap.sqlite") as db:
        db.execute("UPDATE capability SET expires = 0")
    with pytest.raises(ValueError):
        store.begin_setup(token, "browser")


def test_callback_can_only_be_consumed_once_under_concurrency(setup_store: Path) -> None:
    state = store.begin_setup(store.issue_setup_token(), "browser")

    def consume() -> bool:
        try:
            store.consume_setup(state, "browser")
            return True
        except ValueError:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: consume(), range(2))) == [False, True]


@pytest.mark.asyncio
async def test_manifest_requires_owner_capability_and_origin(
    client: httpx.AsyncClient, setup_store: Path
) -> None:
    endpoint = "/api/v1/admin/github/setup/start"
    token = store.issue_setup_token()
    assert (await client.post(endpoint, json={"token": token})).status_code == 403
    assert (
        await client.post(endpoint, json={"token": "x" * 43}, headers={"Origin": "http://localhost:3000"})
    ).status_code == 403
    response = await client.post(endpoint, json={"token": token}, headers={"Origin": "http://localhost:3000"})
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "SameSite=lax" in response.headers["set-cookie"]
    assert response.headers["cache-control"] == "no-store"
    manifest = response.json()["manifest"]
    assert manifest["public"] is True
    assert "hook_attributes" not in manifest
    assert manifest["default_events"] == []
    assert response.json()["webhook_active"] is False
    assert manifest["callback_urls"] == ["http://localhost:8000/api/v1/auth/github/callback"]
    assert manifest["setup_url"].endswith("/api/v1/github/installations/callback?redirect=true")
    assert token not in response.text


@pytest.mark.asyncio
async def test_hosted_manifest_keeps_https_webhook(
    client: httpx.AsyncClient, setup_store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "api_base_url", "https://orion.example.com")
    monkeypatch.setattr(settings, "web_base_url", "https://orion.example.com")
    monkeypatch.setattr(settings, "allowed_origins", ["https://orion.example.com"])
    monkeypatch.setattr(settings, "session_cookie_secure", True)
    response = await client.post(
        "/api/v1/admin/github/setup/start",
        json={"token": store.issue_setup_token()},
        headers={"Origin": "https://orion.example.com"},
    )
    assert response.status_code == 200
    assert response.json()["webhook_active"] is True
    manifest = response.json()["manifest"]
    assert manifest["hook_attributes"] == {"url": "https://orion.example.com/webhooks/github", "active": True}
    assert "workflow_run" in manifest["default_events"]


@pytest.mark.asyncio
async def test_missing_or_forged_callback_does_not_store_credentials(
    client: httpx.AsyncClient, setup_store: Path
) -> None:
    result = await client.get(
        "/api/v1/admin/github/setup/callback", params={"code": "invalid", "state": "x" * 43}
    )
    assert result.status_code == 400
    assert store.load_credentials() == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "upstream_status,webhook_secret", [(201, "fixture-webhook"), (201, None), (422, None)]
)
async def test_conversion_contract_storage_and_replay(
    client: httpx.AsyncClient,
    setup_store: Path,
    monkeypatch: pytest.MonkeyPatch,
    upstream_status: int,
    webhook_secret: str | None,
) -> None:
    credentials = app_credentials()
    response = await client.post(
        "/api/v1/admin/github/setup/start",
        json={"token": store.issue_setup_token()},
        headers={"Origin": "http://localhost:3000"},
    )
    state = parse_qs(urlsplit(response.json()["registration_url"]).query)["state"][0]
    calls = []

    class GitHubFixture:
        async def __aenter__(self) -> "GitHubFixture":
            return self

        async def __aexit__(self, *args: object) -> None:
            pass

        async def post(self, url: str, **kwargs: object) -> httpx.Response:
            calls.append(url)
            return httpx.Response(
                upstream_status,
                request=httpx.Request("POST", url),
                json={
                    "id": 123456,
                    "slug": credentials["GITHUB_APP_SLUG"],
                    "client_id": credentials["GITHUB_CLIENT_ID"],
                    "client_secret": credentials["GITHUB_CLIENT_SECRET"],
                    "pem": credentials["GITHUB_APP_PRIVATE_KEY"],
                    "webhook_secret": webhook_secret,
                },
            )

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: GitHubFixture())
    callback = "/api/v1/admin/github/setup/callback"
    result = await client.get(callback, params={"code": "fixture-code", "state": state})
    assert result.status_code == 303
    assert result.headers["cache-control"] == "no-store"
    assert "Max-Age=0" in result.headers["set-cookie"]
    assert credentials["GITHUB_CLIENT_SECRET"] not in result.text + str(result.headers)
    assert calls == ["https://api.github.com/app-manifests/fixture-code/conversions"]
    assert bool(store.load_credentials()) == (upstream_status == 201)
    assert result.headers["location"].endswith(
        "setup=complete" if upstream_status == 201 else "setup=failed_exchange"
    )
    if upstream_status == 201:
        assert store.load_credentials()["GITHUB_WEBHOOK_SECRET"] == (webhook_secret or "")
    replay = await client.get(callback, params={"code": "fixture-code", "state": state})
    assert replay.status_code in (400, 409)
    assert len(calls) == 1
    await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_import_requires_owner_link_and_never_echoes_secrets(
    client: httpx.AsyncClient, setup_store: Path
) -> None:
    credentials = app_credentials()
    body = {
        "token": "x" * 43,
        "app_id": "123456",
        "client_id": "Iv1.fixture",
        "client_secret": credentials["GITHUB_CLIENT_SECRET"],
        "private_key": credentials["GITHUB_APP_PRIVATE_KEY"],
    }
    endpoint = "/api/v1/admin/github/setup/import"
    assert (await client.post(endpoint, json=body)).status_code == 403
    assert (
        await client.post(endpoint, json=body, headers={"Origin": "http://localhost:3000"})
    ).status_code == 403
    invalid = {**body, "private_key": "secret-too-short"}
    response = await client.post(endpoint, json=invalid, headers={"Origin": "http://localhost:3000"})
    assert response.status_code == 422
    assert "secret-too-short" not in response.text
    assert body["client_secret"] not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert not store.load_credentials()


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["valid", "wrong_client", "rejected"])
async def test_import_verifies_app_and_stores_only_matching_credentials(
    client: httpx.AsyncClient,
    setup_store: Path,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    credentials = app_credentials()
    body = {
        "token": store.issue_setup_token(),
        "app_id": "123456",
        "client_id": "Iv1.fixture",
        "client_secret": credentials["GITHUB_CLIENT_SECRET"],
        "private_key": credentials["GITHUB_APP_PRIVATE_KEY"],
    }

    class GitHubFixture:
        async def __aenter__(self) -> "GitHubFixture":
            return self

        async def __aexit__(self, *args: object) -> None:
            pass

        async def get(self, url: str, headers: dict[str, str]) -> httpx.Response:
            assert url == "https://api.github.com/app"
            assert headers["Authorization"].startswith("Bearer ")
            assert body["client_secret"] not in str(headers)
            return httpx.Response(
                401 if case == "rejected" else 200,
                request=httpx.Request("GET", url),
                json={
                    "id": 123456,
                    "client_id": "different" if case == "wrong_client" else "Iv1.fixture",
                    "slug": "orion-existing",
                },
            )

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: GitHubFixture())
    response = await client.post(
        "/api/v1/admin/github/setup/import", json=body, headers={"Origin": "http://localhost:3000"}
    )
    assert response.status_code == (200 if case == "valid" else 400)
    assert body["client_secret"] not in response.text
    assert "PRIVATE KEY" not in response.text
    assert bool(store.load_credentials()) == (case == "valid")
    if case == "valid":
        assert response.json() == {"app_slug": "orion-existing"}
        assert get_settings().github_app_slug == "orion-existing"
        assert store.load_credentials()["GITHUB_CLIENT_SECRET"] == body["client_secret"]
        assert store.load_credentials()["GITHUB_WEBHOOK_SECRET"] == ""
        assert (
            await client.post(
                "/api/v1/admin/github/setup/import", json=body, headers={"Origin": "http://localhost:3000"}
            )
        ).status_code == 409
