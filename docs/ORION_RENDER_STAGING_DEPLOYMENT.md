# ORION Render Staging Deployment Guide

This document describes the staged cloud deployment architecture for ORION on Render, preserving existing managed data (`orion-postgres-staging`), Supabase authentication, and fail-closed security defaults.

> **Important:** Never commit real API keys, webhook secrets, database passwords, or GitHub App private keys to git. Configure all secrets directly inside the Render Dashboard Environment Groups / Service Environment settings.

---

## 1. Service Topology (Staging)

| Service | Render Type | Runtime / Dockerfile | Start Command |
| :--- | :--- | :--- | :--- |
| **Database** | Render Managed PostgreSQL (`orion-postgres-staging`) | Postgres 17 | Managed (`postgres://...`, normalized automatically to `postgresql+asyncpg://`) |
| **Broker / Cache** | Render Key Value (Redis) | Redis 7+ | Managed (`rediss://...` TLS automatically configures Celery SSL) |
| **API (`orion-api`)** | Web Service | Python 3.11 / `infra/Dockerfile.api` | `uvicorn orion_api.main:app --host 0.0.0.0 --port $PORT` |
| **Worker (`orion-worker`)** | Background Worker | Python 3.11 / `infra/Dockerfile.worker` | `celery -A orion_worker.tasks worker --loglevel=info` |
| **Scheduler (`orion-beat`)** | Background Worker | Python 3.11 / `infra/Dockerfile.worker` | `celery -A orion_worker.tasks beat --loglevel=info --schedule=/tmp/orion-celerybeat` |
| **Web (`orion-web`)** | Web Service | Node 22 / `apps/web/Dockerfile` | `npm start` |

---

## 2. Database & Migrations

`orion_api.config.normalize_database_url()` (used by `orion_api.db.session` and `infra/migrations/env.py`) automatically translates standard Render `postgres://` and `postgresql://` connection strings to `postgresql+asyncpg://`.

Run database schema migrations once per deployment (or as a Render Pre-Deploy Command on `orion-api`):

```bash
uv run alembic upgrade head
```

---

## 3. Environment Variables Reference

### Shared / Backend (`orion-api`, `orion-worker`, `orion-beat`)

```env
APP_ENV=staging
DATABASE_URL=postgres://<USER>:<PASSWORD>@<HOST>/<DB_NAME>
REDIS_URL=rediss://<USER>:<PASSWORD>@<REDIS_HOST>:<PORT>

API_BASE_URL=https://orion-api-staging.onrender.com
WEB_BASE_URL=https://orion-web-staging.onrender.com
ALLOWED_ORIGINS=["https://orion-web-staging.onrender.com","tauri://localhost","http://tauri.localhost"]

# Security Secrets (generate >= 32 random bytes per secret)
SESSION_SECRET=<GENERATE_HIGH_ENTROPY_SECRET>
CSRF_SECRET=<GENERATE_HIGH_ENTROPY_SECRET>
CREDENTIAL_ENCRYPTION_KEY=<GENERATE_DEDICATED_FERNET_OR_32BYTE_KEY>
SESSION_COOKIE_SECURE=true

# Supabase Auth
SUPABASE_URL=https://<PROJECT_REF>.supabase.co
SUPABASE_ANON_KEY=<SUPABASE_ANON_KEY>
# Set SUPABASE_JWT_SECRET only if your project uses legacy HS256; RS256/ES256 tokens verify via JWKS automatically.

# GitHub App (Read-Only Monitoring Initially)
GITHUB_APP_ID=<GITHUB_APP_ID>
GITHUB_APP_SLUG=<GITHUB_APP_SLUG>
GITHUB_CLIENT_ID=<GITHUB_CLIENT_ID>
GITHUB_CLIENT_SECRET=<GITHUB_CLIENT_SECRET>
GITHUB_APP_PRIVATE_KEY=<PEM_PRIVATE_KEY>
GITHUB_WEBHOOK_SECRET=<GENERATE_WEBHOOK_SECRET>

# Safe Staged Feature Toggles
ENABLE_GITHUB_WRITE_ACTIONS=false
ENABLE_SANDBOX_EXECUTION=false
SANDBOX_ADAPTER=local_isolated
```

### Web Frontend (`orion-web`)

```env
NODE_ENV=production
NEXT_PUBLIC_API_BASE_URL=https://orion-api-staging.onrender.com
NEXT_PUBLIC_SUPABASE_URL=https://<PROJECT_REF>.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=<SUPABASE_ANON_KEY>
```

---

## 4. Supabase Redirect & CORS Checklist

Before enabling OAuth login on staging:

1. In **Supabase Dashboard -> Authentication -> URL Configuration**:
   - Set **Site URL** to `https://orion-web-staging.onrender.com`.
   - Add Redirect URLs:
     - `https://orion-web-staging.onrender.com/**`
     - `https://orion-api-staging.onrender.com/auth/callback*`
2. In **GitHub App Settings -> Webhook & Callback**:
   - Webhook URL: `https://orion-api-staging.onrender.com/api/v1/webhooks/github`
   - User authorization callback URL: `https://orion-api-staging.onrender.com/api/v1/github/oauth/callback`

---

## 5. Sandbox Execution Policy in Staging vs Dedicated Runner

ORION separates continuous security monitoring (`orion-api` + `orion-worker` + `orion-beat`) from containerized code execution:

- With `ENABLE_SANDBOX_EXECUTION=false` (recommended initial staging mode), `orion-api`, scheduled security scanning, GitHub alert ingestion, webhook triage, and read-only session inspection boot cleanly inside Render managed containers without Docker-in-Docker.
- Setting `ENABLE_SANDBOX_EXECUTION=true` in `staging` or `production` **fails closed** unless `SANDBOX_ADAPTER=docker` and a pinned `SANDBOX_IMAGE_DIGEST` are configured on a host with an isolated Docker daemon. Host subprocess execution of untrusted repositories is never allowed in staging or production.

---

## 6. Post-Deploy Verification & Rollback Checklist

1. **Health & Readiness:**
   - `GET https://orion-api-staging.onrender.com/health/live` returns `{"status":"ok","service":"orion-api"}`.
   - `GET https://orion-api-staging.onrender.com/health/ready` confirms PostgreSQL connectivity.
2. **Auth & Desktop Pairing:**
   - Sign in on `https://orion-web-staging.onrender.com`, verify `/auth/me`.
   - Configure `https://orion-api-staging.onrender.com` in ORION Desktop -> Target Backend Settings -> complete browser PKCE pairing.
3. **Monitoring Pipeline (Read-Only):**
   - Trigger manual scan on a disposable repository (`ENABLE_GITHUB_WRITE_ACTIONS=false`), confirm worker completes scan and records scanner coverage.
4. **Rollback:**
   - Use Render Dashboard "Rollback to previous deploy" for app containers; keep `alembic downgrade` manual and verified before reversing schema migrations.
