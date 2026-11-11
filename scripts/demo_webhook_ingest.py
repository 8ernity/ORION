"""Script to seed an enrolled demo repository and trigger a signed CI repair webhook."""

import asyncio
import hashlib
import hmac
import json
from uuid import uuid4

import httpx
from orion_api.config import get_settings
from orion_api.db.models import Installation, RepoPolicy, Repository, Workspace
from orion_api.db.session import get_session_maker
from sqlalchemy import select


async def seed_and_trigger() -> None:
    settings = get_settings()
    session_maker = get_session_maker()

    async with session_maker() as db:
        existing = (
            await db.execute(select(Repository).where(Repository.full_name == "orion-demo/sample-repo"))
        ).scalar_one_or_none()
        if not existing:
            ws = Workspace(id=str(uuid4()), name="ORION Demo Workspace")
            db.add(ws)
            inst = Installation(
                id=str(uuid4()), workspace_id=ws.id, github_installation_id=99999, active=True
            )
            db.add(inst)
            await db.flush()
            repo = Repository(
                id=str(uuid4()),
                workspace_id=ws.id,
                installation_id=inst.id,
                github_repo_id=1234567,
                full_name="orion-demo/sample-repo",
                default_branch="main",
                enabled=True,
            )
            db.add(repo)
            policy = RepoPolicy(
                id=str(uuid4()),
                repo_id=repo.id,
                policy_json={"enabled": True, "require_approval_for_draft_pr": True},
            )
            db.add(policy)
            await db.commit()
            print(f"Seeded demo repo: {repo.full_name} ({repo.id})")
        else:
            print(f"Using existing demo repo: {existing.full_name} ({existing.id})")

    # Send signed webhook
    webhook_secret = settings.github_webhook_secret or "test-webhook-secret-do-not-use-in-prod"
    payload = {
        "action": "completed",
        "check_run": {
            "id": 88888,
            "name": "pytest-suite",
            "head_sha": "abc1234567890abcdef1234567890abcdef12345",
            "conclusion": "failure",
            "html_url": "https://github.com/orion-demo/sample-repo/runs/88888",
        },
        "repository": {
            "id": 1234567,
            "full_name": "orion-demo/sample-repo",
            "default_branch": "main",
        },
        "installation": {"id": 99999},
    }
    raw_body = json.dumps(payload).encode("utf-8")
    mac = hmac.new(webhook_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    headers = {
        "X-GitHub-Event": "check_run",
        "X-GitHub-Delivery": str(uuid4()),
        "X-Hub-Signature-256": f"sha256={mac}",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient() as client:
        res = await client.post(
            "http://localhost:8000/api/v1/webhooks/github", content=raw_body, headers=headers
        )
        print(f"Webhook delivery status: {res.status_code}")
        print(f"Response: {res.json()}")


if __name__ == "__main__":
    asyncio.run(seed_and_trigger())
