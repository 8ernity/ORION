# ORION v5 — Operational Notes, Known Constraints & Run Guide

**Generated:** 2026-11-11  
**Operating Environment:** Windows / Linux / macOS  
**Current System Health:** All Core Capabilities Operational

---

## 1. Quickstart & Launch Instructions

### 1.1 Local Launch via `start.bat` (Windows)
Run `start.bat` from the repository root:
```bat
start.bat
```
`start.bat` will:
1. Verify Python (`uv`) and Node.js (`npm`).
2. Sync dependencies and run database migrations (`orion.db`).
3. Check Redis status (if available, spins up the Celery worker).
4. Launch the FastAPI server on `http://localhost:8000`.
5. Launch the Next.js Web Dashboard on `http://localhost:3000`.
6. Poll `http://localhost:3000` until compilation completes, then automatically open your browser.

> **Tip for Chrome Users:**  
> If you previously navigated to `http://localhost:3000` while the dev server was compiling, Chrome may have cached the unstyled SSR page. Simply press **Ctrl + F5** (hard refresh) to load all styled stylesheets.

### 1.2 Production Run (No Dev Compilation Delay)
To run the web console with instant startup and precompiled assets:
```bash
# Terminal 1: Backend
uv run uvicorn orion_api.main:app --host 0.0.0.0 --port 8000

# Terminal 2: Web Dashboard
cd apps/web
npm run build
npm run start -p 3000
```

---

## 2. Environment Configuration Guide

Create or verify `.env` in the project root:

```env
# Database & Security
DATABASE_URL=sqlite+aiosqlite:///orion.db
SECRET_KEY=generate-a-secure-random-key-here
ENVIRONMENT=production
CORS_ORIGINS=["http://localhost:3000","http://127.0.0.1:3000"]

# AI Providers (Any or All)
GEMINI_API_KEY=your_gemini_api_key
GROQ_API_KEY=your_groq_api_key
OPENROUTER_API_KEY=your_openrouter_api_key
CLOUDFLARE_API_KEY=your_cloudflare_api_key
CLOUDFLARE_ACCOUNT_ID=your_cloudflare_account_id

# GitHub App Integration
GITHUB_APP_ID=123456
GITHUB_APP_PRIVATE_KEY_PATH=keys/github-private-key.pem
GITHUB_APP_INSTALLATION_ID=78901234
# Alternatively, use Personal Access Token:
GITHUB_TOKEN=ghp_your_personal_access_token
```

---

## 3. Operational Constraints & Design Notes

1. **Celery Worker & Redis:**
   - In environments without Redis installed, ORION gracefully degrades to in-process synchronous or threadpool task execution for CLI and test runs. For high-volume concurrent background tasks in production, run Redis (e.g. `docker run -d -p 6379:6379 redis:7-alpine`).
2. **Docker Sandboxing:**
   - On Windows local environments without Docker Desktop active, ORION runs tasks in isolated subprocess directories with timeout boundaries and path jail policies. For high-concurrency multi-tenant cloud deployments, set `SANDBOX_TYPE=docker` to enforce kernel-level cgroup isolation.
3. **Draft Pull Requests:**
   - By policy default (R0), ORION always opens Draft Pull Requests to prevent premature CI triggers or unintended code merges. This is an intentional security design choice.
